from django.db.models import Q
from rest_framework import serializers

from .models import Account, Category, Transaction, UserProfile


def visible_categories(user):
    """Shared defaults plus the user's own categories."""
    return Category.objects.filter(Q(user=user) | Q(user__isnull=True))


class OwnedSerializer(serializers.ModelSerializer):
    @property
    def user(self):
        return self.context["request"].user


class ProfileSerializer(OwnedSerializer):
    class Meta:
        model = UserProfile
        fields = ["phone_number", "default_currency", "monthly_budget"]


class AccountSerializer(OwnedSerializer):
    class Meta:
        model = Account
        fields = ["id", "name", "account_type", "currency", "phone_or_account_ref", "current_balance"]

    def validate_name(self, value):
        clash = Account.objects.filter(user=self.user, name__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("You already have an account with this name.")
        return value

    def validate_currency(self, value):
        if self.instance and value != self.instance.currency and self.instance.transactions.exists():
            raise serializers.ValidationError("Currency cannot change once there are transactions.")
        return value


class CategorySerializer(OwnedSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "icon", "type", "is_default"]
        read_only_fields = ["is_default"]

    def validate_name(self, value):
        clash = visible_categories(self.user).filter(name__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("A category with this name already exists.")
        return value


class TransactionSerializer(OwnedSerializer):
    account_name = serializers.CharField(source="account.name", read_only=True)
    currency = serializers.CharField(source="account.currency", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)
    category_icon = serializers.CharField(source="category.icon", read_only=True, default=None)

    class Meta:
        model = Transaction
        fields = ["id", "account", "account_name", "currency", "category", "category_name",
                  "category_icon", "amount", "fee_amount", "transaction_type", "reference_code",
                  "merchant_or_counterparty", "raw_narration", "source", "timestamp"]
        read_only_fields = ["source"]
        validators = []  # duplicates are checked in validate_reference_code

    def get_fields(self):
        fields = super().get_fields()
        # Users may only link their own accounts and visible categories
        fields["account"].queryset = Account.objects.filter(user=self.user)
        fields["category"].queryset = visible_categories(self.user)
        return fields

    def validate_reference_code(self, value):
        value = value.strip().upper()
        if value:
            clash = Transaction.objects.filter(user=self.user, reference_code=value)
            if self.instance:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError("A transaction with this reference already exists.")
        return value


class ImportRowSerializer(TransactionSerializer):
    """A previewed row being saved. Duplicates are skipped by the view, not rejected."""
    new_balance = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    source = serializers.ChoiceField(choices=["SMS_PASTE", "CSV_IMPORT"])

    class Meta(TransactionSerializer.Meta):
        fields = TransactionSerializer.Meta.fields + ["new_balance"]
        read_only_fields = []

    def validate_reference_code(self, value):
        return value.strip().upper()


class ChatMessageSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(max_length=4000)
