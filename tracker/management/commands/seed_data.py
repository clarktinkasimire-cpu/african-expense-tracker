"""python manage.py seed_data  -> demo user with sample TZS and KES data."""
import random
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from tracker.defaults import ensure_default_categories
from tracker.models import Account, Category, Transaction
from tracker.services import record_transaction

USERNAME, PASSWORD = "demo", "Demo@12345"


class Command(BaseCommand):
    help = "Create a demo user with realistic African mobile money and bank transactions."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_data creates a public demo password; it only runs with DEBUG=True.")
        ensure_default_categories()
        random.seed(42)
        existing = User.objects.filter(username=USERNAME).first()
        if existing and not existing.check_password(PASSWORD):
            raise CommandError("A user called 'demo' with a different password exists; not touching it.")
        if existing:
            existing.delete()  # safe to re-run: the demo data is rebuilt

        user = User.objects.create_user(USERNAME, password=PASSWORD)
        profile = user.profile
        profile.phone_number, profile.default_currency = "+255712345678", "TZS"
        profile.monthly_budget = Decimal("1500000.00")
        profile.save()

        def account(name, kind, currency, ref, opening):
            return Account.objects.create(user=user, name=name, account_type=kind, currency=currency,
                                          phone_or_account_ref=ref, current_balance=Decimal(opening))

        mpesa = account("M-Pesa", "MOBILE_MONEY", "TZS", "+255712345678", "350000")
        mixx = account("Mixx by Yas", "MOBILE_MONEY", "TZS", "+255652000111", "120000")
        bank = account("CRDB Bank", "BANK", "TZS", "****4821", "2500000")
        cash = account("Cash", "CASH", "TZS", "", "150000")
        kenya = account("M-Pesa Kenya", "MOBILE_MONEY", "KES", "+254712345678", "18000")
        categories = {c.name: c for c in Category.objects.filter(user=None)}
        now = timezone.now()
        counter = 0

        def add(acc, category, amount, party, days_ago, kind="DEBIT", fee=0):
            nonlocal counter
            counter += 1
            when = now - timedelta(days=days_ago, hours=random.randint(0, 9), minutes=random.randint(0, 59))
            if days_ago == 0:
                when = now - timedelta(minutes=counter % 50)
            record_transaction({
                "user": user, "account": acc, "category": categories[category],
                "amount": Decimal(amount), "fee_amount": Decimal(fee), "transaction_type": kind,
                "reference_code": f"SEED{counter:05d}", "merchant_or_counterparty": party,
                "raw_narration": f"Sample: {party}", "timestamp": when,
                "source": Transaction.Source.MANUAL if acc == cash else Transaction.Source.SMS_PASTE,
            })

        for days_ago in range(100, -1, -1):
            day = timezone.localtime(now - timedelta(days=days_ago)).day
            if day == 1:
                add(bank, "Salary", 1800000, "Monthly salary", days_ago, "CREDIT")
                add(bank, "Transfers", 700000, "Transfer to M-Pesa", days_ago, fee=2500)
                add(mpesa, "Transfers", 700000, "Transfer from CRDB", days_ago, "CREDIT")
                add(kenya, "Salary", 25000, "Freelance client", days_ago, "CREDIT")
            if day == 3:
                add(bank, "Rent", 350000, "Landlord - Sinza", days_ago, fee=1500)
                add(bank, "Mobile Money Fees", 3000, "Bank monthly charge", days_ago)
            if days_ago % 2 == 0:
                add(mpesa, "Transport/Boda", random.choice([2000, 3000, 4500, 6000]), "Bolt Boda", days_ago)
            if days_ago % 4 == 0:
                add(mpesa, "Groceries", random.randrange(18000, 65000, 500), "Shoprite Mlimani", days_ago, fee=900)
            if days_ago % 5 == 1:
                add(cash, "Dining", random.randrange(5000, 20000, 500), "Mama Ntilie lunch", days_ago)
            if days_ago % 7 == 2:
                add(mixx, "Airtime & Data", random.choice([5000, 10000]), "Yas data bundle", days_ago)
            if days_ago % 9 == 0:
                add(kenya, "Groceries", random.randrange(600, 2500, 50), "Naivas", days_ago, fee=23)
            if days_ago % 12 == 3:
                add(mpesa, "Utilities/LUKU", random.choice([20000, 30000]), "LUKU TANESCO", days_ago, fee=700)
            if days_ago % 15 == 4:
                add(kenya, "Transport/Boda", random.choice([150, 300]), "Matatu / boda", days_ago)
            if days_ago % 30 == 8:
                add(mixx, "Healthcare", 25000, "Duka la Dawa", days_ago, fee=600)
                add(mpesa, "Transfers", 50000, "Sent to family", days_ago, fee=1200)
                add(mixx, "Transfers", 50000, "Received from friend", days_ago, "CREDIT")

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {counter} transactions. Log in as '{USERNAME}' / '{PASSWORD}'."))
