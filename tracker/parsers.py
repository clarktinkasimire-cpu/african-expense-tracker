"""Turns SMS alerts and CSV statements into plain dictionaries.

Nothing here touches the database, so it is easy to test.
Supports English and Swahili wording (M-Pesa, Airtel Money, Mixx by Yas,
MTN MoMo and common bank alerts). Providers change their wording, so add
new keywords below when a real message is not recognised.
"""
import csv
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.utils import timezone

MAX_AMOUNT = Decimal("999999999999.99")

# 1. A money value with its currency: "Ksh1,250.00", "TZS 10,000", "5,000 NGN"
CUR = r"(?:TZS|TSHS?|KES|KSHS?|UGX|USHS?|NGN|GHS|GH₵|GHC|ZAR|₦)"
NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?"
MONEY_RE = re.compile(
    rf"(?:(?<![A-Za-z]){CUR}\.?\s*(?P<a>{NUM}))|(?:(?P<b>{NUM})\s*{CUR}(?![A-Za-z]))", re.I)

# 2. Words that appear just BEFORE a fee or a balance
FEE_LABEL = re.compile(
    r"(transaction cost|transaction fee|fees? charged|charges?|fees?|makato(?: ya [\w\s]+?)?|ada|gharama(?: ya [\w\s]+?)?|"
    r"levy|tozo|vat|e-?levy)\s*(?:is|ni|of|:|,|-|\.)*\s*$", re.I)
BALANCE_LABEL = re.compile(
    r"(balance|bal\b|salio(?:\s+[\w-]+){0,5}?)\s*(?:is|ni|:|,|-|\.)*\s*$", re.I)
LIMIT_LABEL = re.compile(r"(amount you can transact[\w\s]*|limit)\s*(?:is|:|,)*\s*$", re.I)

# 3. Direction keywords (checked in order)
CREDIT_WORDS = r"you have received|received|umepokea|umepokelea|credited|\bCR\b|deposit(?:ed)?|cash[- ]?in|umeweka|give .{0,30}cash to"
DEBIT_WORDS = (r"sent to|you have sent|paid|payment|imetumwa|imelipwa|umetuma|umelipa|umetoa|imetolewa|"
               r"withdraw[n]?|bought|umenunua|purchase|debited|\bDR\b|\bsent\b|transferred")
FAILED = re.compile(r"\b(failed|declined|reversed|insufficient|not successful|haikufanikiwa|haijakamilika|"
                    r"hautoshi|OTP|verification code)\b", re.I)

# 4. Reference number
REF_PATTERNS = [
    r"(?:Trans(?:action)?\.?\s*ID|TxnID|Txn\s*ID|Ref(?:erence)?(?:\s*(?:No|Number))?|"
    r"Kumbukumbu(?:\s*(?:No|Na))?|Muamala\s*(?:No|Na)|Financial Transaction Id|Receipt(?:\s*No)?)"
    r"\s*[.:#]*\s*(?P<ref>[A-Z0-9][A-Z0-9.\-]{4,40})",
    # M-Pesa style: code at the very start, then "Confirmed"
    r"^\s*(?P<ref>(?=[A-Z0-9]*\d)[A-Z0-9]{8,12})\b\s*(?:Confirmed|Imethibitishwa)",
]

NAME_END = (r"(?=\s+(?:on|at|tarehe|for|via|new|fee|charge|balance|current)\b|\s*\+?\d{9,}|"
            r"\s+0\d{8,}|\s*[.,;](?:\s|$)|$)")
PARTY_PATTERNS = [
    rf"\b(?:sent to|paid to|payment of [\w₵₦.,\s]+? to|imetumwa kwa|imelipwa kwa|umetuma [\w.,\s]+? kwa|"
    rf"umelipa [\w.,\s]+? kwa|to)\s+(?P<p>[A-Z0-9][\w&'\-/ ]{{1,60}}?){NAME_END}",
    rf"\b(?:from|kutoka kwa|kutoka|wakala)\s+(?P<p>[A-Z0-9][\w&'\-/ ]{{1,60}}?){NAME_END}",
    rf"\b(?:Desc(?:ription)?|Narration)\s*:\s*(?P<p>.+?)(?=\s+(?:Date|Avail|Bal|Ref)\b|[.;]\s|$)",
]

DATE_RE = re.compile(
    r"(?P<date>\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}-[A-Za-z]{3}-\d{2,4})"
    r"(?:\s*(?:,|at|saa)?\s*(?P<time>\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?))?", re.I)
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%y", "%d/%m/%Y", "%d-%m-%y", "%d-%m-%Y", "%d-%b-%y", "%d-%b-%Y"]
TIME_FORMATS = ["%H:%M", "%H:%M:%S", "%I:%M%p", "%I:%M:%S%p"]


def to_decimal(text):
    """'1,250.50' -> Decimal('1250.50'). Returns None if not a usable number."""
    cleaned = re.sub(r"[^\d.\-()]", "", str(text or ""))
    negative = cleaned.startswith(("-", "("))
    cleaned = cleaned.strip("-()")
    try:
        value = Decimal(cleaned).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    if not value.is_finite() or value > MAX_AMOUNT:
        return None
    return -value if negative else value


def parse_datetime(date_text, time_text=""):
    """Day-first dates, as used across Africa. Returns an aware datetime or None."""
    day = None
    for fmt in DATE_FORMATS:
        try:
            day = datetime.strptime(date_text.strip(), fmt)
            break
        except ValueError:
            continue
    if day is None:
        return None
    clock = re.sub(r"\s+", "", time_text or "").upper()
    for fmt in TIME_FORMATS:
        try:
            t = datetime.strptime(clock, fmt)
            day = day.replace(hour=t.hour, minute=t.minute, second=t.second)
            break
        except ValueError:
            continue
    return timezone.make_aware(day)


def split_messages(text):
    """Messages are separated by blank lines, or one M-Pesa message per line."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    result = []
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) > 1 and all(len(MONEY_RE.findall(ln)) >= 1 and len(ln) > 60 for ln in lines):
            result.extend(lines)
        else:
            result.append(" ".join(lines))
    return result


def parse_sms(message):
    """Returns (transaction_dict, None) or (None, reason_it_was_skipped)."""
    text = " ".join(message.split())
    failed = FAILED.search(text)
    if failed:
        return None, f"Looks like a failed, reversed or security message ('{failed.group(0)}')"

    # Step 1: sort each money value into fee, balance or amount
    amounts, fee, balance = [], Decimal("0.00"), None
    previous_end = 0
    for match in MONEY_RE.finditer(text):
        before = text[previous_end:match.start()][-60:]
        previous_end = match.end()
        value = to_decimal(match.group("a") or match.group("b"))
        if value is None or LIMIT_LABEL.search(before):
            continue
        if FEE_LABEL.search(before):
            fee += value
        elif BALANCE_LABEL.search(before):
            balance = value if balance is None else balance
        else:
            amounts.append(value)
    if not amounts or amounts[0] <= 0:
        return None, "No transaction amount found"

    # Step 2: direction is whichever keyword appears first
    credit = re.search(CREDIT_WORDS, text, re.I)
    debit = re.search(DEBIT_WORDS, text, re.I)
    warnings = []
    if credit and (not debit or credit.start() <= debit.start()):
        direction = "CREDIT"
    else:
        direction = "DEBIT"
        if not debit:
            warnings.append("Direction unclear: assumed money out")

    # Step 3: reference, counterparty and date
    reference = ""
    for pattern in REF_PATTERNS:
        found = re.search(pattern, text, re.I)
        if found and any(c.isdigit() for c in found.group("ref")):
            reference = found.group("ref").rstrip(".-").upper()
            break
    if not reference:
        warnings.append("No reference code: duplicates are harder to detect")

    party = ""
    order = [1, 0, 2] if direction == "CREDIT" else [0, 1, 2]
    for index in order:
        found = re.search(PARTY_PATTERNS[index], text, re.I)
        if found:
            party = found.group("p").strip(" -")[:120]
            break
    if re.search(r"airtime|bundle|salio la simu", text, re.I) and not party:
        party = "Airtime"
    if re.search(r"withdraw|umetoa|imetolewa", text, re.I):
        party = f"Withdrawal {party}".strip()[:120]

    stamp = None
    found = DATE_RE.search(text)
    if found:
        stamp = parse_datetime(found.group("date"), found.group("time"))
    if stamp is None:
        warnings.append("No date found: using the current time")

    currency_match = re.search(CUR, text, re.I)
    currency = ""
    if currency_match:
        token = currency_match.group(0).upper()
        currency = {"TSH": "TZS", "TSHS": "TZS", "KSH": "KES", "KSHS": "KES", "USH": "UGX",
                    "USHS": "UGX", "GH₵": "GHS", "GHC": "GHS", "₦": "NGN"}.get(token, token)

    return {
        "amount": amounts[0], "fee_amount": fee, "transaction_type": direction,
        "reference_code": reference, "merchant_or_counterparty": party,
        "raw_narration": text, "timestamp": stamp or timezone.now(),
        "has_date": stamp is not None, "new_balance": balance,
        "currency": currency, "warnings": warnings,
    }, None


# ---------------------------------------------------------------- CSV ---
CSV_ALIASES = {
    "date": ["date", "completiontime", "transactiondate", "datetime", "valuedate"],
    "details": ["details", "description", "narration", "particulars", "remarks"],
    "party": ["merchant", "counterparty", "recipient", "payee", "otherpartyinfo"],
    "amount": ["amount"],
    "credit": ["paidin", "credit", "moneyin", "deposit"],
    "debit": ["withdrawn", "debit", "moneyout", "withdrawal", "paidout"],
    "type": ["type", "transactiontype", "drcr"],
    "fee": ["fee", "charge", "charges", "transactioncost"],
    "reference": ["receiptno", "reference", "referencecode", "ref", "transactionid", "transid"],
    "balance": ["balance", "runningbalance"],
    "status": ["transactionstatus", "status"],
}


def _key(name):
    return re.sub(r"[^a-z]", "", (name or "").lower())


def parse_csv(content):
    """Returns (rows, errors). Needs a header row with a date and an amount column."""
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    headers = {_key(h): h for h in (reader.fieldnames or [])}
    columns = {field: next((headers[a] for a in names if a in headers), None)
               for field, names in CSV_ALIASES.items()}
    if not columns["date"] or not (columns["amount"] or columns["debit"] or columns["credit"]):
        return [], ["CSV needs a date column and an amount (or paid in / withdrawn) column"]

    rows, errors = [], []
    for number, record in enumerate(reader, start=2):
        if number > 2001:
            errors.append("Only the first 2000 rows were read")
            break

        def cell(field):
            return (record.get(columns[field]) or "").strip() if columns[field] else ""

        status = cell("status").lower()
        if status and status not in ("completed", "success", "successful"):
            errors.append(f"Row {number}: skipped, status is '{status}'")
            continue
        parts = cell("date").replace("T", " ").split(" ", 1)
        stamp = parse_datetime(parts[0], parts[1] if len(parts) > 1 else "")
        if stamp is None:
            errors.append(f"Row {number}: unreadable date '{cell('date')}'")
            continue

        credit, debit = to_decimal(cell("credit")), to_decimal(cell("debit"))
        if credit:
            amount, direction = abs(credit), "CREDIT"
        elif debit:
            amount, direction = abs(debit), "DEBIT"
        else:
            value = to_decimal(cell("amount"))
            if not value:
                errors.append(f"Row {number}: no amount")
                continue
            kind = cell("type").upper()
            direction = "CREDIT" if kind in ("CREDIT", "CR") else "DEBIT"
            if kind not in ("CREDIT", "CR", "DEBIT", "DR"):
                direction = "DEBIT" if value < 0 else "CREDIT"
            amount = abs(value)

        details = cell("details")
        party = cell("party")
        if not party:
            found = re.search(r"\b(?:to|from|at)\b\s*-?\s*(.+)$", details, re.I)
            party = found.group(1) if found else details
        rows.append({
            "amount": amount, "fee_amount": abs(to_decimal(cell("fee")) or Decimal("0.00")),
            "transaction_type": direction, "reference_code": cell("reference").upper()[:64],
            "merchant_or_counterparty": party[:120], "raw_narration": details,
            "timestamp": stamp, "has_date": True, "new_balance": to_decimal(cell("balance")),
            "currency": "", "warnings": [],
        })
    return rows, errors
