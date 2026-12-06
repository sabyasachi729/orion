<p align="center"><img src="frontend/public/orion-logo.svg" width="120" alt="ORION logo"></p>

# ORION — Your Money. Your Universe. Your Future.

A personal finance tracker that understands plain words. Type a sentence,
and ORION files it in the right place — no manual sections, no spreadsheets.

> **"I received ₹50,000 as salary"** → income, Salary, ₹50,000
> **"Dad gave ₹2000 for some work"** → income, Gift, ₹2,000
> **"Paid ₹10,000 as rentals"** → expense, Rent, ₹10,000

Everything runs on your own computer: frontend, backend and database in
one app at **http://localhost:8000**. It starts completely blank — your
money, your data, nothing pre-filled.

## What ORION does

- **Talk-to-add dialog box** — type in plain words; ORION detects the amount,
  income/expense and category. If it is unsure, it asks you instead of
  guessing with your money.
- **Day and month tracking** — daily totals and monthly summaries, with
  filters for any date range.
- **Monthly budget with a 75% warning** — set a budget; ORION warns you when
  spending crosses 75% of it.
- **Analytics** — income vs expenses vs assets, category breakdowns, cash
  left after spending and assets, month-over-month trends. With one month
  of data the trend shows your daily running total instead of an empty line.
- **Future predictions** — projects the next months from your past spending,
  always with a range and an honest note. It never pretends a prediction
  is a fact, and it says so when there is not enough history yet.
- **Goals, recurring payments, assets, liabilities, investments, net worth.**
- **AI advisor** — plain-language insights from your real data (top spends
  including asset purchases, where your income went, biggest day, spikes,
  budget risk). Savings are always shown honestly: spending plus assets,
  then the cash actually left. No external AI service, nothing leaves your
  computer.
- **Import / export** — CSV in (with a preview first) and CSV out.
- **Total delete** — remove a wrong entry and it is gone from the screen,
  the backend **and** the database.
- **Workspaces** — keep separate money spaces (personal, household, business).

## Install (first time only)

You need **Python 3.12 or newer** and **PostgreSQL 16** (both free).
Node.js is **not** needed to run ORION — the app is already built inside
(`app/static/` ships with the repo).

### 1. Install PostgreSQL 16

- **Windows:** download the installer from
  [postgresql.org/download/windows](https://www.postgresql.org/download/windows),
  run it, and remember the password you set for the `postgres` user — the
  setup below asks for it once.
- **macOS:** `brew install postgresql@16`, then
  `brew services start postgresql@16`.
- **Linux (Debian/Ubuntu):** `sudo apt install postgresql-16`, then
  `sudo systemctl start postgresql`.

PostgreSQL must be running whenever you use ORION. On Windows, if it ever
stops, start it from Services → postgresql-x64-16 → Start.

### 2. Set up ORION

**Easiest way (Windows):** double-click `setup-orion.bat`, answer the two
password questions, then double-click `start-orion.bat`.

**Or in PowerShell, from the ORION folder:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts\setup_postgres.py
```

`setup_postgres.py` asks for your PostgreSQL `postgres` password once
(the one you chose when installing PostgreSQL), then creates the `orion`
database and role for you and writes the `.env` file. When it asks for a
password for the new `orion` role, choose your own — pressing Enter uses
the default, which is fine on your own PC. If PowerShell blocks the activation
script, run this once:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

To rebuild the frontend yourself (only needed if you change it):
`cd frontend && npm install && npm run build` — the output lands in
`app/static/`.

## Start ORION

```powershell
python start.py
```

Then open **http://localhost:8000** in your browser. Register once, create
your workspace, and start typing in the dialog box.

To stop it, press `Ctrl+C` in the PowerShell window.

## Email verification on sign-up

Signing up creates your account, but you cannot sign in until you
have proven the email is yours: ORION sends a 6-digit code to that
email (or a link — both work for 30 minutes). Enter the code on the
verify screen and you are in. With no email set up, the code is shown
on the verify screen instead — that always works on a local install.
If you signed in before and are asked to verify, use **Send a new
code** on the verify screen; signing in stays blocked until then.

## Password reset by email (optional)

Running ORION on your own PC does **not** block sending mail. If
you give ORION an email account to send from, it connects out to your mail
provider just like any mail client, and forgot-password sends you a reset
link. With nothing set up, forgot-password shows the 6-digit reset code on
screen instead — that always works on a local install.

To set up email (Gmail example):

1. Turn on 2-Step Verification on your Google account.
2. Create an **App Password**: Google Account → Security → App passwords →
   pick "Mail", copy the 16-letter password.
3. In your `.env` file, add:
   ```text
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=you@gmail.com
   SMTP_PASSWORD=your-16-letter-app-password
   SMTP_FROM=you@gmail.com
   SMTP_USE_TLS=true
   ```
   Use the App Password here — never your normal Gmail password.
4. Restart ORION (`python start.py`). Forgot-password now emails the link.
   The link points to `http://localhost:8000`, so it only opens on this PC.

## First steps inside the app

1. Register with your name, email and a password, then verify your
   email with the 6-digit code (see "Email verification on sign-up").
2. Create a workspace and pick its kind — **Personal**, **Joint** or **Business**
   (or Custom). For Joint, enter each member (name + relation). For a Business
   group, enter each member plus their equity share in % (must add up to 100).
   Your workspace's one account is created for you automatically — there is
   nothing to add by hand. You can create more workspaces later.
3. Type in the dialog box: `Paid ₹10,000 as rentals` → check the preview → Confirm.
4. Set a monthly budget on the Budgets page.

## The dialog box — what it understands

- Amounts: `₹50,000`, `Rs. 750`, `50000 rupees`, `50k`, `2.5 lakh`, `1 crore`,
  `2 lakhs`, `five thousand`, `₹2,00,000`
- Income: received, got, salary, credited, earned, refund, "Dad gave…"
- Expenses: paid, spent, bought, bill, rent, groceries, travel, EMI…
- Assets: buying a durable thing is an asset, not an expense — `bought a car`
  is a Vehicle, `bought a flat` is Property, `bought gold` is an Investment.
  `paid for car service` is still an expense (buying vs maintaining).
- Liabilities: taking on debt is a liability, not an expense — `took a home
  loan`, `borrowed ₹10,000 from Dad`, `credit card due`. Paying an EMI is
  an expense.
- Transfers: `moved ₹10,000 to savings`, `transferred to my other account`.
- Categories: Housing (a home, a flat, a plot), Rent, Groceries, Utilities,
  Travel, Transport, Food, Shopping, Entertainment, Health, Education,
  Investments, Subscriptions, Salary, Business, Freelance, Gift/Family…
- Dates: `today`, `yesterday`, `last Monday`, `on 5th`, `on 12 Dec`,
  `on 17th of oct 2026`, `on 05/12/2026`
- Misspellings are understood (`recieved` is `received`).
- People and places: `from Dad`, `to landlord`, `at Big Bazaar`
- Joint/business workspaces: if a member's name appears in the sentence
  ("Ravi bought groceries"), the entry is tagged to that person.
- Forecasts: 3, 6 or 12 months ahead, from your own history.

If a sentence is unclear ("bought stuff" — no amount), ORION shows what it
could not tell and lets you fill it in. Nothing is saved until you confirm.
Confidence is honest: a weak guess is shown as low/medium confidence, never
as a confident one.

## How the pieces fit

| Part | Technology |
|---|---|
| Frontend | React + TypeScript + Vite + Tailwind CSS |
| Backend | FastAPI (Python), one server on port 8000 |
| Database | PostgreSQL 16, SQLAlchemy 2, Alembic migrations |
| Money | Exact decimals (₹, paise-accurate) |
| Login | Server-side sessions, HTTP-only cookie |

Project layout: `app/` (backend), `frontend/` (React source),
`app/static/` (built frontend served by FastAPI), `migrations/` (Alembic),
`tests/` (pytest), `scripts/` (setup helpers).

## For developers

```powershell
# run the tests (needs a local PostgreSQL with orion_test database)
python -m pytest tests -q

# rebuild the frontend after changing it (needs Node.js)
cd frontend
npm install
npm run build
```

## Troubleshooting

- **"Could not connect to PostgreSQL"** — start PostgreSQL (Windows:
  Services → postgresql-x64-16 → Start), then run
  `python scripts\setup_postgres.py` again.
- **Port 8000 already in use** — another ORION is running; close it first.
- **Forgot your password** — click **Forgot password?** on the sign-in page and
  enter your email. Two ways back in:
  - *Email set up* (see "Password reset by email" below): a reset link is
    emailed to you. It works for 30 minutes.
  - *No email set up*: the 6-digit reset code is shown on screen instead —
    type it on the reset page with your new password. This always works
    on a local install.
  You can also change your password any time from **Settings → Password**.
  A reset signs you out everywhere else. Your old password can never be
  recovered from the database — only a scrambled one-way hash is stored
  there — so resetting it is the only way back in.
  As a last backstop, you can also reset from the command line (your data
  stays untouched — only the password changes):
  `.\.venv\Scripts\python.exe scripts\reset_password.py`
- **Something looks wrong after an update** — stop the app, run
  `python -m alembic upgrade head`, start again.

## Notes

- ORION never sends your data anywhere. There is no cloud, no account
  sync, no tracking — everything stays on your own PC.
- Forecasts are estimates from your own history. They come with a range
  and a clear note that they are not facts.
- Back up your money by exporting CSVs from the Import/Export page, and
  back up PostgreSQL itself if the data matters to you.
