
# Pesa Tracker: African Personal Expense Tracker

Django + Django REST Framework + PostgreSQL, with a Tailwind CSS and vanilla JavaScript frontend.
## Screenshots
![Dashboard](screenshots/dashboard.png)
![SMS import preview](screenshots/import.png)

**Built by** Clark Patrick Tinkasimire, Diploma in Computer Science Engineering, CT University.


## Setup

You need Python 3.10+ and PostgreSQL. Node.js is only needed if you change the styling
(`static/css/app.css` is already built).

### 1. Create the database
Open `psql` as the postgres superuser (Linux: `sudo -u postgres psql`, Windows: "SQL Shell (psql)"):
```sql
CREATE USER expense_user WITH PASSWORD 'expense_pass' CREATEDB;
CREATE DATABASE expense_tracker OWNER expense_user;
```
`CREATEDB` lets the tests create their temporary database.

### 2. Install
```bash
cd expense_tracker
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # Windows: copy .env.example .env
```
Edit `.env`: set a long random `SECRET_KEY` and your database password.

### 3. Create tables, load sample data, run
```bash
python manage.py migrate
python manage.py seed_data
python manage.py runserver
```
Open http://127.0.0.1:8000 and log in as **demo** / **Demo@12345**, or register your own user.
`seed_data` only runs with `DEBUG=True` and rebuilds the demo user each time.

### 4. Turn on the AI (optional)
Put `GEMINI_API_KEY` or `OPENAI_API_KEY` in `.env` and restart. Without a key, the chat answers
only fee/transport, top-category and budget questions, and categories come from keyword rules.

### Tests and styling
```bash
python manage.py test tracker
npm install && npm run build:css   # only after changing Tailwind classes
```

## Folder structure
```
expense_tracker/
├── manage.py, requirements.txt, package.json, .env.example
├── config/            settings.py, urls.py, wsgi.py
├── tracker/
│   ├── models.py      database schema
│   ├── parsers.py     SMS and CSV parsing
│   ├── services.py    balances and analytics
│   ├── ai.py          assistant tools and auto-categorisation
│   ├── serializers.py, views.py (API), web_views.py (pages), urls.py, forms.py
│   ├── defaults.py, signals.py, admin.py, tests.py
│   ├── migrations/
│   └── management/commands/seed_data.py
├── templates/         base.html, registration/, tracker/
├── static/            css/app.css, js/
├── frontend/input.css Tailwind source
└── samples/           sms_samples.txt, statement.csv
```

## API (session login + CSRF token)
| Method | URL | Purpose |
|---|---|---|
| GET/POST/PATCH/DELETE | `/api/accounts/`, `/api/categories/`, `/api/transactions/` | CRUD |
| GET | `/api/transactions/?start=&end=&account=&category=&search=` | Filters |
| POST | `/api/transactions/parse-sms/` | `account` + `text` or CSV `file`; preview only |
| POST | `/api/transactions/import/` | `{"rows": [...]}` from the preview |
| GET | `/api/dashboard/?month=YYYY-MM&currency=TZS` | Analytics |
| GET/PATCH | `/api/profile/` | Phone, currency, budget |
| POST | `/api/ai/chat/` | `{"messages": [{"role": "user", "content": "..."}]}` |

## How the numbers work
- Each account has its own currency. Totals never mix TZS and KES; there is no conversion.
- Spending excludes transfers. Fees = every `fee_amount` plus charges in a FEE category.
- Budget used = spending + fees this month, in your default currency.
- The month-end projection is a simple daily average, so a big early payment (rent) inflates it.
- If an SMS reports a balance and it is the newest transaction, the account takes that balance.

## Privacy
Pasted SMS text is stored in your database as `raw_narration`. With an AI key set, merchant names
and narrations are sent to Google or OpenAI (runs of 6+ digits are masked for categorisation), and
chat questions plus the figures the assistant looks up are sent too.

## Before putting it online
Set `DEBUG=False`, a real `SECRET_KEY` and `ALLOWED_HOSTS`; serve over HTTPS with a proper server
(for example gunicorn + WhiteNoise); add rate limiting on login; add backups and encryption at rest.
This version does not verify phone numbers or connect to bank or mobile money APIs.
The `API_WEBHOOK` source exists in the schema, but no webhook endpoint is built.
