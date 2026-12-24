"""Business rules: balances, date ranges and analytics (all read by the API and the AI)."""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db import transaction as db_transaction
from django.db.models import F, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import ZERO, Account, Transaction


def money(value):
    return f"{Decimal(value or 0):.2f}"


# ---------------------------------------------------------- balances ---
def adjust_balance(account_id, delta):
    Account.objects.filter(pk=account_id).update(current_balance=F("current_balance") + delta)


@db_transaction.atomic
def record_transaction(data, reported_balance=None):
    """Creates a transaction and updates the balance.

    If the SMS/statement reports a balance, trust it when this is the newest
    transaction on the account. Older rows with a balance leave it unchanged.
    """
    account = Account.objects.select_for_update().get(pk=data["account"].pk)
    txn = Transaction.objects.create(**data)
    if reported_balance is None:
        adjust_balance(account.pk, txn.balance_effect)
    elif not account.transactions.filter(timestamp__gt=txn.timestamp).exists():
        Account.objects.filter(pk=account.pk).update(current_balance=reported_balance)
    return txn


@db_transaction.atomic
def remove_transaction(txn):
    adjust_balance(txn.account_id, -txn.balance_effect)
    txn.delete()


# ------------------------------------------------------------- dates ---
def day_start(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def month_range(month=None):
    """month is 'YYYY-MM'. Returns (first_day, last_day)."""
    today = timezone.localdate()
    first = today.replace(day=1)
    if month:
        first = datetime.strptime(month, "%Y-%m").date()
    next_month = (first + timedelta(days=32)).replace(day=1)
    return first, next_month - timedelta(days=1)


def between(user, currency, start, end):
    return Transaction.objects.filter(
        user=user, account__currency=currency,
        timestamp__gte=day_start(start), timestamp__lt=day_start(end + timedelta(days=1)))


# --------------------------------------------------------- analytics ---
def total(queryset, field="amount", **filters):
    return queryset.filter(**filters).aggregate(v=Coalesce(Sum(field), ZERO))["v"]


def summary(user, currency, start, end):
    """Transfers between your own accounts are neither income nor spending."""
    rows = between(user, currency, start, end)
    credits = rows.filter(transaction_type="CREDIT").exclude(category__type="TRANSFER")
    debits = rows.filter(transaction_type="DEBIT")
    spending_rows = debits.exclude(category__type__in=["TRANSFER", "FEE"])
    spending = total(spending_rows)
    fees = total(rows, "fee_amount") + total(debits, category__type="FEE")

    by_category = (spending_rows.values(name=F("category__name"), icon=F("category__icon"))
                   .annotate(total=Sum("amount")).order_by("-total"))
    categories = [{"name": r["name"] or "Uncategorised", "icon": r["icon"] or "❔",
                   "total": money(r["total"])} for r in by_category]
    return {
        "currency": currency, "start": start.isoformat(), "end": end.isoformat(),
        "income": money(total(credits)), "spending": money(spending), "fees": money(fees),
        "total_out": money(spending + fees),
        "transfers_out": money(total(debits, category__type="TRANSFER")),
        "net": money(total(credits) - spending - fees),
        "categories": categories,
    }


def budget_status(user):
    """This month's money out (spending + fees) against the monthly budget."""
    profile = user.profile
    start, end = month_range()
    today = timezone.localdate()
    spent = Decimal(summary(user, profile.default_currency, start, today)["total_out"])
    budget = profile.monthly_budget
    projected = (spent / today.day * end.day).quantize(Decimal("0.01"))
    percent = round(spent / budget * 100, 1) if budget else None
    if not budget:
        status = "no_budget"
    elif spent > budget:
        status = "over"
    elif projected > budget:
        status = "at_risk"
    else:
        status = "on_track"
    return {
        "currency": profile.default_currency, "budget": money(budget), "spent": money(spent),
        "remaining": money(budget - spent), "percent_used": float(percent) if percent is not None else None,
        "projected_month_end": money(projected), "day_of_month": today.day,
        "days_in_month": end.day, "status": status,
    }


def search(user, currency, start, end, text="", limit=20):
    rows = between(user, currency, start, end).select_related("account", "category")
    if text:
        rows = rows.filter(Q(merchant_or_counterparty__icontains=text) | Q(raw_narration__icontains=text)
                           | Q(category__name__icontains=text))
    return [{"date": timezone.localtime(t.timestamp).date().isoformat(), "account": t.account.name,
             "category": t.category.name if t.category else "Uncategorised",
             "type": t.transaction_type, "amount": money(t.amount), "fee": money(t.fee_amount),
             "merchant": t.merchant_or_counterparty} for t in rows[:limit]]
