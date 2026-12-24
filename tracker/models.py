"""Database schema. Money is ALWAYS DecimalField(14, 2), never float."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

CURRENCIES = [(c, c) for c in ("TZS", "KES", "NGN", "UGX", "GHS", "ZAR")]
E164 = RegexValidator(r"^\+[1-9]\d{7,14}$", "Use E.164 format, e.g. +255712345678")
MONEY = {"max_digits": 14, "decimal_places": 2}
ZERO = Decimal("0.00")


class UserProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    phone_number = models.CharField(max_length=16, blank=True, validators=[E164])
    default_currency = models.CharField(max_length=3, choices=CURRENCIES, default="TZS")
    monthly_budget = models.DecimalField(**MONEY, default=ZERO, validators=[MinValueValidator(ZERO)])

    def __str__(self):
        return f"{self.user} ({self.default_currency})"


class Account(models.Model):
    class Type(models.TextChoices):
        MOBILE_MONEY = "MOBILE_MONEY", "Mobile money"
        BANK = "BANK", "Bank"
        CASH = "CASH", "Cash"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="accounts")
    name = models.CharField(max_length=60)
    account_type = models.CharField(max_length=12, choices=Type.choices)
    # Each account has its own currency, so TZS and KES are never added together
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="TZS")
    phone_or_account_ref = models.CharField(max_length=40, blank=True)
    current_balance = models.DecimalField(**MONEY, default=ZERO)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="unique_account_name")]

    def __str__(self):
        return f"{self.name} ({self.currency})"


class Category(models.Model):
    class Type(models.TextChoices):
        INCOME = "INCOME", "Income"
        EXPENSE = "EXPENSE", "Expense"
        TRANSFER = "TRANSFER", "Transfer"
        FEE = "FEE", "Fee"

    # user is empty for the shared default categories
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                             on_delete=models.CASCADE, related_name="categories")
    name = models.CharField(max_length=60)
    icon = models.CharField(max_length=8, default="🏷️")
    type = models.CharField(max_length=8, choices=Type.choices, default=Type.EXPENSE)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"
        constraints = [
            models.UniqueConstraint(fields=["user", "name"], name="unique_user_category"),
            models.UniqueConstraint(fields=["name"], condition=Q(user__isnull=True),
                                    name="unique_default_category"),
        ]

    def __str__(self):
        return self.name


class Transaction(models.Model):
    class Type(models.TextChoices):
        CREDIT = "CREDIT", "Money in"
        DEBIT = "DEBIT", "Money out"

    class Source(models.TextChoices):
        MANUAL = "MANUAL", "Manual"
        SMS_PASTE = "SMS_PASTE", "SMS paste"
        CSV_IMPORT = "CSV_IMPORT", "CSV import"
        API_WEBHOOK = "API_WEBHOOK", "API webhook"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transactions")
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="transactions")
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="transactions")
    amount = models.DecimalField(**MONEY, validators=[MinValueValidator(Decimal("0.01"))])
    fee_amount = models.DecimalField(**MONEY, default=ZERO, validators=[MinValueValidator(ZERO)])
    transaction_type = models.CharField(max_length=6, choices=Type.choices)
    reference_code = models.CharField(max_length=64, blank=True)
    merchant_or_counterparty = models.CharField(max_length=120, blank=True)
    raw_narration = models.TextField(blank=True)
    source = models.CharField(max_length=12, choices=Source.choices, default=Source.MANUAL)
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-timestamp", "-id"]
        indexes = [models.Index(fields=["user", "timestamp"])]
        constraints = [
            # The database itself blocks duplicate imports
            models.UniqueConstraint(fields=["user", "reference_code"], condition=~Q(reference_code=""),
                                    name="unique_reference_per_user"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="amount_positive"),
            models.CheckConstraint(condition=Q(fee_amount__gte=0), name="fee_not_negative"),
        ]

    @property
    def balance_effect(self):
        """How much this transaction changes the account balance."""
        if self.transaction_type == self.Type.CREDIT:
            return self.amount - self.fee_amount
        return -(self.amount + self.fee_amount)

    def __str__(self):
        return f"{self.transaction_type} {self.amount} {self.merchant_or_counterparty}"
