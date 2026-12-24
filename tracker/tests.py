from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import Account, Category, Transaction
from .parsers import parse_csv, parse_sms, split_messages

SAMPLES = Path(settings.BASE_DIR) / "samples"
D = Decimal


class ParserTests(TestCase):
    def test_sample_messages(self):
        rows = [parse_sms(m)[0] for m in split_messages((SAMPLES / "sms_samples.txt").read_text())]
        expected = [
            ("1250.00", "22.00", "4310.50", "TJK4AB1C23", "NAIVAS SUPERMARKET", "KES"),
            ("25000.00", "500.00", "182400.00", "8CD5XY7Z90", "JUMA HASSAN", "TZS"),
            ("10000.00", "300.00", "54700.00", "PP261215.1830.A12345", "ASHA MUSA", "TZS"),
            ("45.00", "0.45", "300.50", "40318877201", "MELCOM LTD", "GHS"),
            ("5000.00", "0.00", "120000.00", "FT26346XY9", "POS TRF SHOPRITE", "NGN"),
        ]
        got = [(str(r["amount"]), str(r["fee_amount"]), str(r["new_balance"]), r["reference_code"],
                r["merchant_or_counterparty"], r["currency"]) for r in rows]
        self.assertEqual(got, expected)
        self.assertEqual({r["transaction_type"] for r in rows}, {"DEBIT"})

    def test_money_received_and_failed_messages(self):
        row, _ = parse_sms("9AA1BB2CC3 Imethibitishwa. Umepokea Tsh50,000.00 kutoka kwa NEEMA JOHN "
                           "tarehe 1/12/26 saa 9:00 AM. Salio lako la M-Pesa ni Tsh60,000.00.")
        self.assertEqual((row["transaction_type"], row["amount"], row["merchant_or_counterparty"]),
                         ("CREDIT", D("50000.00"), "NEEMA JOHN"))
        self.assertIsNone(parse_sms("Failed. You have insufficient funds to send Ksh500.00")[0])
        self.assertIsNone(parse_sms("Hello, see you at 5")[0])

    def test_csv(self):
        rows, errors = parse_csv((SAMPLES / "statement.csv").read_text())
        self.assertEqual(errors, [])
        self.assertEqual([(r["amount"], r["transaction_type"]) for r in rows],
                         [(D("1500.00"), "DEBIT"), (D("3000.00"), "CREDIT"), (D("850.00"), "DEBIT")])


@mock.patch.dict("os.environ", {"GEMINI_API_KEY": "", "OPENAI_API_KEY": ""})
class ApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("asha", password="Str0ng-pass!")
        self.account = Account.objects.create(user=self.user, name="M-Pesa", account_type="MOBILE_MONEY",
                                              current_balance=D("100000"))
        self.client = APIClient()
        self.client.force_login(self.user)

    def balance(self):
        self.account.refresh_from_db()
        return self.account.current_balance

    def add(self, **extra):
        data = {"account": self.account.pk, "amount": "1000.00", "fee_amount": "100.00",
                "transaction_type": "DEBIT", "reference_code": "abc123", **extra}
        return self.client.post("/api/transactions/", data, format="json")

    def test_crud_keeps_balance_right_and_blocks_duplicates(self):
        response = self.add()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.balance(), D("98900.00"))
        self.assertEqual(self.add().status_code, 400)
        url = f"/api/transactions/{response.data['id']}/"
        self.assertEqual(self.client.patch(url, {"amount": "2000.00"}, format="json").status_code, 200)
        self.assertEqual(self.balance(), D("97900.00"))
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.balance(), D("100000.00"))

    def test_parse_preview_then_import_twice(self):
        text = (SAMPLES / "sms_samples.txt").read_text().split("\n\n")[1]
        preview = self.client.post("/api/transactions/parse-sms/", {"account": self.account.pk, "text": text})
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(Transaction.objects.count(), 0)
        rows = preview.data["rows"]
        first = self.client.post("/api/transactions/import/", {"rows": rows}, format="json")
        self.assertEqual(first.data, {"created": 1, "skipped_duplicates": 0})
        self.assertEqual(self.balance(), D("182400.00"))
        again = self.client.post("/api/transactions/import/", {"rows": rows}, format="json")
        self.assertEqual(again.data, {"created": 0, "skipped_duplicates": 1})

    def test_csv_upload(self):
        upload = SimpleUploadedFile("s.csv", (SAMPLES / "statement.csv").read_bytes())
        response = self.client.post("/api/transactions/parse-sms/", {"account": self.account.pk, "file": upload})
        self.assertEqual(len(response.data["rows"]), 3, response.data)

    def test_users_cannot_touch_each_others_data(self):
        txn = self.add().data["id"]
        other = APIClient()
        other.force_login(User.objects.create_user("eve", password="Str0ng-pass!"))
        self.assertEqual(other.get(f"/api/transactions/{txn}/").status_code, 404)
        self.assertEqual(other.post("/api/transactions/", {"account": self.account.pk, "amount": "1",
                         "transaction_type": "DEBIT"}, format="json").status_code, 400)
        default = Category.objects.filter(user=None).first()
        self.assertEqual(other.delete(f"/api/categories/{default.pk}/").status_code, 403)

    def test_login_required_and_csrf_enforced(self):
        self.assertIn(APIClient().get("/api/accounts/").status_code, (401, 403))
        strict = APIClient(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.post("/api/ai/chat/", {}, format="json").status_code, 403)

    def test_bad_input_is_a_400_not_a_crash(self):
        self.assertEqual(self.client.get("/api/transactions/?start=nonsense").status_code, 400)
        self.assertEqual(self.client.get("/api/dashboard/?month=9999-99").status_code, 400)

    @override_settings(DEBUG=True)
    def test_seed_dashboard_and_offline_chat(self):
        call_command("seed_data", stdout=mock.Mock())
        call_command("seed_data", stdout=mock.Mock())  # re-running must work
        self.client.force_login(User.objects.get(username="demo"))
        data = self.client.get("/api/dashboard/").data
        self.assertGreater(D(data["spending"]), 0)
        self.assertGreater(D(data["fees"]), 0)
        for question in ("fees and transport this month?", "top 3 categories", "am I on budget?"):
            reply = self.client.post("/api/ai/chat/", {"messages": [{"role": "user", "content": question}]},
                                     format="json")
            self.assertEqual(reply.data["mode"], "offline")
            self.assertIn("TZS", reply.data["reply"])
        for page in ("/", "/transactions/", "/import/", "/settings/"):
            self.assertEqual(self.client.get(page).status_code, 200)

    def test_gemini_tool_loop(self):
        from . import ai
        replies = [
            {"role": "model", "parts": [{"functionCall": {"name": "get_budget_status", "args": {}}}]},
            {"role": "model", "parts": [{"text": "Done"}]},
        ]
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "test"}), \
                mock.patch.object(ai, "_gemini", side_effect=replies):
            self.assertEqual(ai.answer(self.user, [{"role": "user", "content": "budget?"}]), ("Done", "gemini"))

    def test_openai_tool_loop(self):
        from . import ai
        replies = [
            {"role": "assistant", "tool_calls": [{"id": "1", "function": {
                "name": "get_budget_status", "arguments": "{}"}}]},
            {"role": "assistant", "content": "Done"},
        ]
        with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "test"}), \
                mock.patch.object(ai, "_openai", side_effect=replies):
            self.assertEqual(ai.answer(self.user, [{"role": "user", "content": "budget?"}]), ("Done", "openai"))
