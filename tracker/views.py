"""REST API. Every queryset is filtered by request.user."""
from datetime import date, timedelta

from django.db import IntegrityError
from django.db import transaction as db_transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from . import ai, parsers, services
from .models import CURRENCIES, Account, Transaction
from .serializers import (AccountSerializer, CategorySerializer, ChatMessageSerializer, ImportRowSerializer,
                          ProfileSerializer, TransactionSerializer, visible_categories)

MAX_UPLOAD = 1024 * 1024  # 1 MB


class AIThrottle(UserRateThrottle):
    scope = "ai"


class AccountViewSet(viewsets.ModelViewSet):
    serializer_class = AccountSerializer
    pagination_class = None

    def get_queryset(self):
        return Account.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class CategoryViewSet(viewsets.ModelViewSet):
    serializer_class = CategorySerializer
    pagination_class = None

    def get_queryset(self):
        return visible_categories(self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    def perform_update(self, serializer):
        self._not_default(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._not_default(instance)
        instance.delete()

    def _not_default(self, category):
        if category.user_id is None:
            raise PermissionDenied("Default categories cannot be changed.")


class TransactionViewSet(viewsets.ModelViewSet):
    serializer_class = TransactionSerializer

    def get_queryset(self):
        """Filters: ?start= &end= &account= &category= &search="""
        rows = Transaction.objects.filter(user=self.request.user).select_related("account", "category")
        p = self.request.query_params
        try:
            if p.get("start"):
                rows = rows.filter(timestamp__gte=services.day_start(date.fromisoformat(p["start"])))
            if p.get("end"):
                end = date.fromisoformat(p["end"]) + timedelta(days=1)
                rows = rows.filter(timestamp__lt=services.day_start(end))
            if p.get("account"):
                rows = rows.filter(account_id=int(p["account"]))
            if p.get("category"):
                rows = rows.filter(category_id=int(p["category"]))
        except (ValueError, OverflowError):
            raise ValidationError({"detail": "Invalid filter value."})
        if p.get("search"):
            text = p["search"]
            rows = rows.filter(Q(merchant_or_counterparty__icontains=text) | Q(raw_narration__icontains=text)
                               | Q(reference_code__icontains=text))
        return rows

    def perform_create(self, serializer):
        data = {**serializer.validated_data, "user": self.request.user}
        serializer.instance = services.record_transaction(data)

    @db_transaction.atomic
    def perform_update(self, serializer):
        old = Transaction.objects.select_for_update().get(pk=serializer.instance.pk)
        services.adjust_balance(old.account_id, -old.balance_effect)
        new = serializer.save()
        services.adjust_balance(new.account_id, new.balance_effect)

    def perform_destroy(self, instance):
        services.remove_transaction(instance)

    # ---- Step 1 of import: parse and preview (nothing is saved) ----
    @action(detail=False, methods=["post"], url_path="parse-sms", throttle_classes=[AIThrottle])
    def parse_sms(self, request):
        try:
            account = Account.objects.get(user=request.user, pk=int(request.data.get("account")))
        except (Account.DoesNotExist, TypeError, ValueError, OverflowError):
            raise ValidationError({"account": "Choose one of your accounts."})

        upload = request.FILES.get("file")
        if upload:
            if upload.size > MAX_UPLOAD:
                raise ValidationError({"file": "CSV must be 1 MB or smaller."})
            try:
                content = upload.read().decode("utf-8-sig")
            except UnicodeDecodeError:
                raise ValidationError({"file": "Save the file as CSV (UTF-8)."})
            rows, errors = parsers.parse_csv(content)
            source = "CSV_IMPORT"
        else:
            text = str(request.data.get("text") or "").strip()
            if not text or len(text) > 50000:
                raise ValidationError({"text": "Paste between 1 and 50,000 characters."})
            rows, errors, source = [], [], "SMS_PASTE"
            for number, message in enumerate(parsers.split_messages(text), start=1):
                row, reason = parsers.parse_sms(message)
                if row:
                    rows.append(row)
                else:
                    errors.append(f"Message {number}: {reason}")

        categories = list(visible_categories(request.user))
        suggestions = ai.suggest_categories(rows, categories)
        known = set(Transaction.objects.filter(
            user=request.user, reference_code__in=[r["reference_code"] for r in rows if r["reference_code"]]
        ).values_list("reference_code", flat=True))

        preview = []
        for row, category in zip(rows, suggestions):
            ref = row["reference_code"]
            duplicate = ref in known if ref else False
            if ref:
                known.add(ref)  # also catches repeats inside the same paste/file
            warnings = list(row["warnings"])
            if row["currency"] and row["currency"] != account.currency:
                warnings.append(f"Message is in {row['currency']} but the account is {account.currency}")
            if not ref and row["has_date"] and account.transactions.filter(
                    amount=row["amount"], timestamp=row["timestamp"],
                    transaction_type=row["transaction_type"]).exists():
                warnings.append("Possible duplicate: same amount and time already saved")
            preview.append({
                "account": account.pk, "category": category.pk if category else None, "source": source,
                "amount": services.money(row["amount"]), "fee_amount": services.money(row["fee_amount"]),
                "new_balance": None if row["new_balance"] is None else services.money(row["new_balance"]),
                "transaction_type": row["transaction_type"], "reference_code": ref,
                "merchant_or_counterparty": row["merchant_or_counterparty"],
                "raw_narration": row["raw_narration"], "timestamp": row["timestamp"].isoformat(),
                "duplicate": duplicate, "warnings": warnings,
                "currency_mismatch": bool(row["currency"]) and row["currency"] != account.currency,
            })
        return Response({"rows": preview, "errors": errors})

    # ---- Step 2 of import: save the rows the user ticked ----
    @action(detail=False, methods=["post"], url_path="import")
    def import_rows(self, request):
        rows = request.data.get("rows")
        if not isinstance(rows, list) or not 0 < len(rows) <= 2000:
            raise ValidationError({"rows": "Send between 1 and 2000 rows."})
        serializer = ImportRowSerializer(data=rows, many=True, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)

        created, skipped = 0, 0
        # oldest first, so the newest reported balance wins
        for data in sorted(serializer.validated_data, key=lambda d: d.get("timestamp") or timezone.now()):
            balance = data.pop("new_balance", None)
            data["user"] = request.user
            ref = data.get("reference_code")
            if ref and Transaction.objects.filter(user=request.user, reference_code=ref).exists():
                skipped += 1
                continue
            try:
                services.record_transaction(data, balance)
                created += 1
            except IntegrityError:  # saved by another request at the same moment
                skipped += 1
        return Response({"created": created, "skipped_duplicates": skipped})


class DashboardView(APIView):
    """GET /api/dashboard/?month=YYYY-MM&currency=TZS"""

    def get(self, request):
        currency = request.query_params.get("currency") or request.user.profile.default_currency
        if currency not in dict(CURRENCIES):
            raise ValidationError({"currency": "Unknown currency."})
        try:
            start, end = services.month_range(request.query_params.get("month"))
            data = services.summary(request.user, currency, start, end)
        except (ValueError, OverflowError):
            raise ValidationError({"month": "Use YYYY-MM."})
        data["budget"] = services.budget_status(request.user)
        return Response(data)


class ProfileView(APIView):
    def get(self, request):
        return Response(ProfileSerializer(request.user.profile).data)

    def patch(self, request):
        serializer = ProfileSerializer(request.user.profile, data=request.data, partial=True,
                                       context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class ChatView(APIView):
    """POST /api/ai/chat/  {"messages": [{"role": "user", "content": "..."}]}"""
    throttle_classes = [AIThrottle]

    def post(self, request):
        messages = request.data.get("messages")
        if not isinstance(messages, list) or not messages:
            raise ValidationError({"messages": "Send at least one message."})
        serializer = ChatMessageSerializer(data=messages[-10:], many=True)
        serializer.is_valid(raise_exception=True)
        history = [dict(m) for m in serializer.validated_data]
        if history[-1]["role"] != "user":
            raise ValidationError({"messages": "The last message must be from the user."})
        reply, mode = ai.answer(request.user, history)
        return Response({"reply": reply, "mode": mode})
