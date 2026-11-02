# PRISM

**Personal Revenue and Income Statistics Management**

A web application for recording, organising and analysing personal income and expenses.
CBSE Class XII Informatics Practices project (Subject Code 065), session 2026–27.

---

## 1. Introduction

Many people never track their day-to-day spending. Small payments add up unnoticed, and without
records it is hard to answer simple questions: *How much did I spend this month? Where did most
of it go? Am I saving anything?*

PRISM keeps every income and expense record in a PostgreSQL database, analyses the records with
**Pandas** and **NumPy**, draws charts with **Matplotlib**, and lets users export their data as
CSV files. Each user has a private, password-protected account.

## 2. Objectives

- Record income and expenses with name, amount, date, time and an optional note.
- Show the current balance, total income and total expenses from real records.
- Analyse any chosen **day, month or year** with charts and summary tables.
- Export records for a date range to CSV (and import them back).
- Keep each user's data private and secure.
- Demonstrate the Class XI and XII Informatics Practices syllabus in a working application.

## 3. Features

| Area | What it does |
|---|---|
| Accounts | Register, sign in, sign out. Passwords are stored only as secure hashes. |
| Maths CAPTCHA | The sign-in form asks a random question such as `18 + 7 = ?`. |
| Dashboard | All-time balance, income and expenses; recent transactions; share of income spent; first-time help. |
| Analytics | Day / Month / Year picker with previous/next navigation. A plain-language summary of the period. Pie charts (spent vs left over, where money went, where money came from), bar graph (income vs expense), line plot (trend over time), horizontal bar graph (spending by name), histogram (expense sizes), breakdown table, largest and recurring expenses. Every chart can be saved as PNG. |
| Transactions | Add income or expense, search, filter by type, paginate, edit in a dialog, delete with confirmation. |
| Import & export | Export a date range to CSV with Pandas; import a CSV file (invalid and duplicate rows are skipped). |
| About | Explains PRISM, how to use it, what the financial words mean, and the technologies used. |

Charts are only drawn from real data. If a period has no records, or too few for a chart
(the histogram needs at least 5 expenses), PRISM shows an explanation instead.

## 4. Technology stack

| Component | Technology |
|---|---|
| Language | Python 3.12 |
| Data analysis | Pandas, NumPy |
| Visualisation | Matplotlib |
| Web framework | Flask |
| Database | PostgreSQL on Neon |
| Frontend | HTML5, CSS3, JavaScript (no frameworks, no external CDNs) |
| Web hosting | Render (Gunicorn server) |
| Database hosting | Neon |

## 5. Project structure

```
PRISM/
├── core/                    ← ACADEMIC IMPLEMENTATION (the two main Python files)
│   ├── database.py          ← all SQL: tables, INSERT/SELECT/UPDATE/DELETE, aggregates, join
│   └── analysis.py          ← all Pandas, NumPy and Matplotlib: analysis, charts, CSV
│
├── webapp/                  ← additional backend (beyond the syllabus)
│   ├── app.py               ← Flask routes, form validation, error pages
│   └── auth.py              ← registration, login, CAPTCHA, sessions, CSRF protection
│
├── frontend/                ← user interface (beyond the syllabus)
│   ├── templates/           ← HTML pages (Jinja templates)
│   └── static/              ← style.css, app.js, logo.svg
│
├── requirements.txt         ← Python dependencies (install manually)
├── .env.example             ← environment variable template
├── render.yaml              ← Render deployment settings
├── README.md · LICENSE · .gitignore
└── venv/                    ← existing Python 3.12 virtual environment (not committed)
```

`core/` contains only the academic logic. It has no web, login or HTML code, so a teacher can read
it on its own. `webapp/` only *calls* the functions in `core/`.

## 6. Database design

Two related tables (relational model). `user_id` links each transaction to its owner.

**users**

| Column | Type | Constraint |
|---|---|---|
| user_id | SERIAL | **PRIMARY KEY** |
| username | VARCHAR(30) | NOT NULL, UNIQUE (alternate key) |
| email | VARCHAR(120) | NOT NULL, UNIQUE (alternate key) |
| password_hash | VARCHAR(255) | NOT NULL |
| created_at | TIMESTAMP | DEFAULT NOW() |

**transactions**

| Column | Type | Constraint |
|---|---|---|
| transaction_id | SERIAL | **PRIMARY KEY** |
| user_id | INTEGER | NOT NULL, **FOREIGN KEY** → users(user_id) ON DELETE CASCADE |
| transaction_name | VARCHAR(100) | NOT NULL |
| amount | NUMERIC(12,2) | NOT NULL, CHECK (amount > 0) |
| transaction_type | VARCHAR(7) | NOT NULL, CHECK (in 'income', 'expense') |
| transaction_date | DATE | NOT NULL |
| transaction_time | TIME | NOT NULL |
| description | VARCHAR(500) | optional (NULL allowed) |
| created_at | TIMESTAMP | DEFAULT NOW() |

One index on `(user_id, transaction_date)` speeds up the "this user's records between two dates"
query that analytics and export use. Tables are created automatically (`CREATE TABLE IF NOT EXISTS`)
the first time the app receives a request.

## 7. Academic concepts demonstrated

### Class XII Unit 1: Pandas and Matplotlib (`core/analysis.py`)

| Concept | Where it is used |
|---|---|
| Series from a **dictionary** | `summarise()`: `pd.Series({"Income": …, "Expense": …})` |
| Series from an **ndarray** | `summarise()`: `pd.Series(expense_amounts)`, then expenses above the 75th percentile |
| Series from a **scalar** | `make_bucket_table()`: `pd.Series(0.0, index=positions)`, a zero for every hour/day/month |
| Mathematical operations on Series | `zeros.add(…, fill_value=0)`, `Income - Expense`, `cumsum()` |
| head() / tail() | `get_top_expenses()` uses `head()`; `totals_by_name()` uses `tail()` |
| Selection, indexing, slicing | `.loc`, `.iloc`, `iloc[:-(n)]`, column selection |
| DataFrame from a **list of dictionaries** | `make_dataframe()` (database rows), `make_export_csv()` |
| DataFrame from a **dictionary of Series** | `make_bucket_table()` |
| Reading CSV files | `read_import_csv()`: `pd.read_csv()` |
| Iterating | `iterrows()` in `get_top_expenses()`, `get_breakdown_rows()`, `read_import_csv()` |
| Add / delete / rename columns | add `signed_amount`, `bucket`, `Net`; `drop(columns=…)` and `rename(columns=…)` in `get_monthly_breakdown_rows()` |
| Add rows | `active.loc["Total"] = …` (breakdown total), the "Others" row in `totals_by_name()` |
| Boolean indexing | `df[df["transaction_type"] == "expense"]`, valid-row filter on import |
| Exporting CSV | `make_export_csv()`: `df.to_csv()` |
| Line plot | `chart_trend()` |
| Bar graph | `chart_income_vs_expense()`, `chart_expense_distribution()` |
| Histogram | `chart_expense_histogram()` |
| Pie chart (extra, beyond the syllabus) | `chart_pie()`, used by `chart_spent_vs_left()` and `chart_share_by_name()` |
| Title, labels, legend | every chart function |
| Saving plots | `save_chart()`: `figure.savefig()` (and the PNG download link on each chart) |
| NumPy | `np.array()` from a list, `np.where()`, `np.argmax()`, `np.mean()`, `np.percentile()`, `np.arange()` |

### Class XII Unit 2: SQL (`core/database.py`)

| Concept | Where it is used |
|---|---|
| CREATE TABLE, PRIMARY KEY, FOREIGN KEY, UNIQUE, CHECK | `CREATE_TABLES` |
| INSERT | `add_user()`, `add_transaction()`, `add_many_transactions()` |
| SELECT … WHERE, BETWEEN, IS NOT NULL | `get_transactions_between()`, `_search_conditions()` |
| UPDATE | `update_transaction()` |
| DELETE | `delete_transaction()` |
| SUM, COUNT(*), AVG, MAX, MIN | `get_totals_by_type()`, `get_account_overview()` |
| GROUP BY | `get_totals_by_type()`, `get_monthly_summary()`, `get_recurring_expenses()` |
| HAVING | `get_recurring_expenses()`: expenses paid two or more times |
| ORDER BY | all list queries |
| ROUND() | totals and averages; amounts on insert/update |
| LOWER(), UPPER(), TRIM() | case-insensitive login, cleaning names, grouping expense names |
| LEFT(), LENGTH() | description preview in the Transactions table |
| INSTR() → STRPOS() | the search box |
| NOW() | `created_at DEFAULT NOW()` |
| MONTH(), YEAR(), MONTHNAME(), DAYNAME() → EXTRACT / TO_CHAR | `get_monthly_summary()`, day names in `search_transactions()` |
| Equi-join | `get_account_overview()`: `users u, transactions t WHERE u.user_id = t.user_id` |

### PostgreSQL instead of MySQL

The syllabus uses MySQL. PRISM uses PostgreSQL because Neon offers a free hosted PostgreSQL
database that works with Render's free tier. Most SQL is identical. The differences:

| MySQL (syllabus) | PostgreSQL (used in PRISM) |
|---|---|
| `INT AUTO_INCREMENT` | `SERIAL` |
| `UCASE(x)`, `LCASE(x)` | `UPPER(x)`, `LOWER(x)` (MySQL also accepts these) |
| `INSTR(text, part)` | `STRPOS(text, part)` |
| `MID(text, s, n)` | `SUBSTRING(text FROM s FOR n)` |
| `MONTH(d)`, `YEAR(d)`, `DAY(d)` | `EXTRACT(MONTH FROM d)`, `EXTRACT(YEAR FROM d)`, `EXTRACT(DAY FROM d)` |
| `MONTHNAME(d)`, `DAYNAME(d)` | `TO_CHAR(d, 'Month')`, `TO_CHAR(d, 'Day')` |
| `DATE(x)`, `NOW()`, `ROUND()`, `MOD()`, `POWER()` | same names in PostgreSQL |

### SQL syllabus functions that PRISM does not need

These are not used because nothing in a finance tracker needs them, and adding them only for
show would make the code harder to understand. They work the same way in PostgreSQL:

```sql
SELECT POWER(1.08, 5);                      -- growth factor of 8% for 5 years  -> 1.4693...
SELECT MOD(17, 5);                          -- remainder                         -> 2
SELECT LTRIM('  Rent'), RTRIM('Rent  ');    -- remove spaces from one side
SELECT RIGHT('Electricity', 4);             -- last 4 characters                 -> 'city'
SELECT SUBSTRING('Groceries' FROM 1 FOR 4); -- MySQL: MID('Groceries', 1, 4)     -> 'Groc'
SELECT DATE(NOW()), EXTRACT(DAY FROM NOW());
```

### Class XI concepts

Variables and data types, operators, `if/elif/else` (period selection, validation), `for` loops
(building chart labels and table rows), lists and list comprehensions, dictionaries (summary values,
column renaming), functions throughout, and NumPy arrays created from lists.

## 8. Security

- Passwords hashed with Werkzeug (scrypt); plain-text passwords are never stored.
- Session-based login with signed, HTTP-only, SameSite cookies (Secure on HTTPS).
- The session is reset at login, which prevents session fixation.
- Maths CAPTCHA on sign-in. Only a keyed hash of the answer is kept, each question can be used once,
  and it expires after 5 minutes.
- CSRF token on every form.
- All SQL uses parameterised queries (`%s` placeholders), which prevents SQL injection.
- Every transaction query filters by the signed-in `user_id`, so one user can never read, edit,
  delete or export another user's records.
- Server-side validation of every field; database `CHECK` constraints as a second safety net.
- Database errors are logged on the server; users only see a general message.
- Content-Security-Policy and other security headers; private pages are not cached.

## 9. Setup and local run (Windows PowerShell)

The project uses the **existing** Python 3.12 virtual environment in `venv/`.

**1. Activate the virtual environment**

```powershell
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks the script, run this once for the current window, then activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

**2. Install the dependencies (manually)**

```powershell
pip install -r requirements.txt
```

**3. Create a Neon database**

1. Sign in at <https://neon.tech> and create a project (choose the region closest to you).
2. Open **Connect** and copy the connection string. It looks like
   `postgresql://user:password@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require`.

**4. Configure environment variables**

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set:

| Variable | Value |
|---|---|
| `DATABASE_URL` | your Neon connection string (keep `?sslmode=require`) |
| `SECRET_KEY` | a long random string: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `SESSION_COOKIE_SECURE` | `false` locally (`true` on Render) |
| `TIMEZONE_OFFSET_MINUTES` | `330` for India (UTC+5:30) |
| `FLASK_DEBUG` | `true` only while developing |

`.env` is already listed in `.gitignore`, so it will not be committed.

**5. Run PRISM**

```powershell
python -m webapp.app
```

Open <http://127.0.0.1:5000>, create an account and sign in. The tables are created
automatically on the first request.

> If `DATABASE_URL` is missing, the terminal shows a warning and pages show a
> "Database not configured" message until it is set.

**Speed.** PRISM keeps one database connection open instead of opening a new one for every
query, and the dashboard's charts load separately so the page appears first. The remaining wait
depends on the distance to the database: each query makes one trip to the Neon region, so choose
the region closest to you when creating the project. The first page after a long idle period is
slower because Neon has to wake up and PRISM has to reconnect.

## 10. Deploying to Render

The web app runs on Render's free tier and the database stays on Neon. `render.yaml` holds all
the settings. Render builds from GitHub, so push your latest commit first (`.env` stays on your
computer because it is listed in `.gitignore`).

1. Sign in at <https://render.com> and connect your GitHub account.
2. Choose **New → Blueprint** and select the PRISM repository. Render reads `render.yaml`.
3. When asked for `DATABASE_URL`, paste your Neon connection string (the same one as in `.env`).
4. Click **Apply** and wait for the first build to finish.
5. Open the `https://….onrender.com` address and sign in with your existing account. The
   local app and the online app share the same Neon database, so your records are already there.

To set it up by hand instead, create a **Web Service** with these settings:

| Setting | Value |
|---|---|
| Runtime | Python |
| Region | Ohio (the same area as a Neon `us-east-2` database) |
| Build command | `pip install -r requirements.txt` |
| Start command | `gunicorn webapp.app:app --bind 0.0.0.0:$PORT --workers 2 --timeout 60` |
| Health check path | `/about` |

and these environment variables:

| Variable | Value |
|---|---|
| `PYTHON_VERSION` | `3.12.0` |
| `DATABASE_URL` | your Neon connection string |
| `SECRET_KEY` | a long random string (the app refuses to start on Render without it) |
| `SESSION_COOKIE_SECURE` | `true` |
| `TIMEZONE_OFFSET_MINUTES` | `330` |

Notes:

- **Region:** keep the Render service in the same area as the Neon database. If your Neon project
  is in another region, change `region` in `render.yaml` to the closest one.
- **Updates:** every push to `main` deploys automatically.
- **Sleep:** a free Render service sleeps after about 15 minutes without visitors, so the next
  visit can take up to a minute. Neon also pauses when idle.
- **Files:** charts are created in memory and CSV files are sent straight to the browser, so nothing
  depends on Render's disk, which is wiped on every restart.

## 11. CSV format

Exported files (and files for import) use these columns:

```
Transaction ID,Name,Amount,Type,Date,Time,Description
12,Salary,50000.0,Income,2026-10-01,09:00,October salary
13,Groceries,1840.5,Expense,2026-10-02,18:30,
```

For import, `Name`, `Amount`, `Type` (Income/Expense) and `Date` (YYYY-MM-DD) are required.
`Time` (HH:MM) and `Description` are optional. `Transaction ID` is ignored, because new IDs are assigned.

## 12. License

MIT. See [LICENSE](LICENSE).
