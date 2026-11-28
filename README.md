# J.L. FinCore

**Your finances, clearly managed.**

A personal finance application for recording, organising and analysing income and expenses. It
runs on your own Windows computer. CBSE Class XII Informatics Practices project (Subject Code 065),
session 2026–27. (The project was previously named PRISM.)

---

## 1. Introduction

Many people never track their day-to-day spending. Small payments add up unnoticed, and without
records it is hard to answer simple questions: *How much did I spend this month? Where did most
of it go? Am I saving anything?*

J.L. FinCore keeps every income and expense record in a Turso cloud database (libSQL, SQLite-compatible SQL), analyses the records
with **Pandas** and **NumPy**, and draws charts with **Matplotlib**. Each user has a private,
password-protected account and can personalise how the application looks.

## 2. Objectives

- Record income and expenses with name, amount, date, time and an optional note.
- Show the current balance, total income and total expenses from real records.
- Analyse any chosen **day, month or year** with clearly labelled charts and summary tables.
- Bring records in from common file formats, with strict checking, and take them out again.
- Keep each user's data and settings private and secure.
- Be usable by everyone, including keyboard and screen reader users.
- Demonstrate the Class XI and XII Informatics Practices syllabus in a working application.

## 3. Features

| Area | What it does |
|---|---|
| Accounts | Register, sign in, sign out. Passwords are stored only as secure hashes. |
| Maths CAPTCHA | The sign-in form asks a random question such as `18 + 7 = ?`. |
| Dashboard | All-time balance, income and expenses, recent transactions, share of income spent, first-time help. |
| Analytics | Day / Month / Year picker, plain-language summary, seven labelled charts (below), breakdown table, largest and recurring expenses. Every chart can be saved as PNG. |
| Transactions | Add income or expense, search, filter, paginate, edit in a dialog, delete one with confirmation, or select several on a page and delete them together. |
| Import and Export | Import CSV, TSV, Excel, JSON and NumPy files through one strict validation. Export CSV, Excel, JSON, TSV and PDF. |
| Customization | A studio with Appearance, Accent colour and Personalization tabs and a live preview: themes, accent colour, display name, and logo and banner with cropping. |
| Welcome marquee | A moving welcome message with your name on every signed-in page, with a pause button. |
| AI assistant | A floating personal finance chatbot with saved conversations, long-term memory, voice input and spoken replies. See section 10. |
| About | Explains the application, how to use it, and what the financial words mean. |

**Charts.** All are drawn by Matplotlib from your own transactions, in the colours of your theme:

| Chart | What it shows |
|---|---|
| Pie Chart — Income Spent vs Left Over | How much of your income was spent and how much remains. |
| Pie Chart — Expense Distribution | How total expenses are divided among expense names. |
| Pie Chart — Income Sources | How total income is divided among its sources. |
| Bar Graph — Income vs Expenses | Income and expenses for each hour, day or month of the period. |
| Line Graph — Financial Trend | How total income, total expenses and remaining money change over the period. |
| Horizontal Bar Graph — Spending by Name | Total spent on each expense name. |
| Histogram — Expense Size Distribution | How many expenses fall into each amount range. |

If a period has too little data for a chart, the page explains why instead of showing an invented chart.

## 4. Technology stack

| Component | Technology |
|---|---|
| Language | Python 3.12 |
| Data analysis | Pandas, NumPy |
| Visualisation | Matplotlib |
| Web framework | Flask (Gunicorn in production on Render) |
| Database | Turso cloud database, libSQL/SQLite-compatible (`libsql`) |
| Frontend | HTML5, CSS3, JavaScript (no frameworks, no external CDNs) |
| Supporting libraries | Pillow (images), openpyxl and xlrd (Excel), google-genai (assistant) |
| AI models | Google Gemini: `gemini-3.8-flash` (chat), `gemini-3.8-flash-tts` (speech), `gemini-3.5-transcribe` (voice input) |

## 5. Project structure

```
PRISM/                       (the folder name on disk)
├── core/                    ← ACADEMIC IMPLEMENTATION (the two main Python files)
│   ├── database.py          ← SQL: tables, INSERT/SELECT/UPDATE/DELETE, aggregates, join
│   └── analysis.py          ← Pandas, NumPy and Matplotlib: analysis, charts, CSV checking
│
├── webapp/                  ← supporting backend (beyond the syllabus)
│   ├── app.py               ← Flask routes, form validation, error pages
│   ├── auth.py              ← registration, login, CAPTCHA, sessions, CSRF protection
│   ├── file_formats.py      ← converts uploads to CSV and CSV to export formats
│   ├── customization.py     ← display name, logo, banner, saved preferences
│   ├── chatbot.py           ← assistant pages and requests, limits, uploads
│   ├── chatbot_ai.py        ← every Gemini call, prompts, memory, speech
│   ├── chatbot_finance.py   ← the fixed read-only reports the assistant can ask for
│   ├── chatbot_store.py     ← saved settings, conversations and memories
│   └── themes.py            ← every theme colour, and accent readability checks
│
├── frontend/                ← user interface (beyond the syllabus)
│   ├── templates/           ← HTML pages (Jinja templates)
│   └── static/              ← style.css, theme-effects.css, app.js, customization.js, chat.css, chat.js,
│                              chatbot-settings.js, logo.svg, avatars/
│
├── run_local.bat            ← double-click to start the application
├── requirements.txt         ← Python dependencies (install manually)
├── .env.example             ← environment variable template
├── README.md · LICENSE · .gitignore
└── venv/                    ← existing Python 3.12 virtual environment (not committed)
```

`core/` contains only the academic logic, written to be read and explained in a viva. It has no
login, web page or file-conversion code. Everything else *calls* `core/`.

## 6. Database design

The `Prism` database and its tables are created automatically with `CREATE DATABASE IF NOT EXISTS`
and `CREATE TABLE IF NOT EXISTS`. Nothing is ever dropped or
reset, so existing accounts and records are preserved when the application is upgraded.

**users**

| Column | Type | Constraint |
|---|---|---|
| user_id | INT AUTO_INCREMENT | **PRIMARY KEY** |
| username | VARCHAR(30) | NOT NULL, UNIQUE (alternate key) |
| email | VARCHAR(120) | NOT NULL, UNIQUE (alternate key) |
| password_hash | VARCHAR(255) | NOT NULL |
| created_at | TIMESTAMP | DEFAULT NOW() |

**transactions**

| Column | Type | Constraint |
|---|---|---|
| transaction_id | INT AUTO_INCREMENT | **PRIMARY KEY** |
| user_id | INT | NOT NULL, **FOREIGN KEY** → users(user_id) ON DELETE CASCADE |
| transaction_name | VARCHAR(100) | NOT NULL |
| amount | DECIMAL(12,2) | NOT NULL, CHECK (amount > 0) |
| transaction_type | VARCHAR(7) | NOT NULL, CHECK (in 'income', 'expense') |
| transaction_date | DATE | NOT NULL |
| transaction_time | TIME | NOT NULL |
| description | VARCHAR(500) | optional (NULL allowed) |
| created_at | TIMESTAMP | DEFAULT NOW() |

**user_preferences** (one row per user, created by `webapp/customization.py`)

| Column | Purpose |
|---|---|
| user_id | **PRIMARY KEY** and **FOREIGN KEY** → users(user_id) |
| display_name | Custom name, separate from the login username |
| theme, accent_color, seasonal_effects | Appearance settings |
| logo, logo_shape, logo_version | The cropped logo image and its details |
| banner, banner_shape, banner_version | The cropped banner image and its details |

**Assistant tables** (created by `webapp/chatbot_store.py`, each row belongs to one user)

| Table | Purpose |
|---|---|
| chatbot_settings | Name, avatar, form of address, personality, voice, memory switch |
| chatbot_conversations | Title, rolling summary and dates of each conversation |
| chatbot_messages | Each question and reply |
| chatbot_memories | Long-term facts, with category, source and importance |

## 7. Import and Export

CSV is the one format the application really works with. Every other format is converted to it.

```
Import:  uploaded file → checked → converted to CSV → validated by core/analysis.py → saved
Export:  database rows → CSV made by core/analysis.py → converted to the chosen format
```

| Direction | Formats |
|---|---|
| Import | `.csv`, `.tsv`, `.xlsx`, `.xls`, `.json`, `.npy` (up to 5 MB and 5,000 records) |
| Export | CSV, Excel (`.xlsx`), JSON, TSV, PDF |

**CSV template.** On the Import and Export page choose **Download CSV template**. It explains the
format and includes example rows. Replace the examples with your own records. Lines starting with
`#` are instructions and are ignored.

| Column | Required? | Accepted values |
|---|---|---|
| `transaction_name` | Yes | Up to 100 characters |
| `amount` | Yes | A positive number with at most 2 decimal places |
| `transaction_type` | Yes | `income` or `expense` |
| `transaction_date` | Yes | `YYYY-MM-DD`, such as `2026-10-31` |
| `transaction_time` | No | 24-hour `HH:MM`, such as `18:30` (empty means `00:00`) |
| `description` | No | Up to 500 characters |

Files exported by this application can be imported again. They use the headings
`Transaction ID, Name, Amount, Type, Date, Time, Description`, and the ID is ignored.

**Validation.** Files with the wrong columns, or with any invalid record, are rejected as a whole
and nothing is imported. The page lists what to correct, with record numbers. Rows repeated inside
a file are left out and reported, and so are records already in your account, so uploading a file
twice does not count money twice.

JSON files must be a list of records, or an object with a `transactions` list. NumPy files must be
a structured array with named fields, or a 2-D text array with headings in the first row. Files
containing Python objects are refused, because loading them could run code.

## 8. Customization

| Section | Details |
|---|---|
| Display name | Up to 40 characters. Shown in the marquee and around the app. Falls back to your username. |
| Logo | JPG, PNG, WEBP or GIF up to 8 MB. Crop as 1:1 or 2:1. Shown beside your name and in the app branding. |
| Banner | Same file types. Crop as 3:1, 4:1, 5:1 or 6:1. Shown on the dashboard and profile, never taller than 170–220 px. |
| Cropper | Drag, zoom with the slider or mouse wheel, arrow keys, plus and minus keys, and on-screen move buttons. |

The section has three tabs (Appearance, Accent colour, Personalization) beside a live preview that
updates as you make changes.

**Themes** apply immediately, follow you across every page, and are saved to your account.

| Category | Theme | Signature effect |
|---|---|---|
| Normal | Dark | Soft drifting glow in your accent colour |
| Normal | Light | Soft drifting wash of your accent colour |
| Special | White & Teal | Slow teal aurora and fine shimmering hairlines |
| Special | Midnight Blue & Silver | A beam of light passing over quiet stars |
| Special | Emerald & Champagne | Gold flecks rising and a champagne shimmer |
| Special | Burgundy & Rose Gold | Warm breathing light and rose-gold reflections |
| Special | Graphite & Copper | Brushed metal and a copper light on the side rail |
| Special | Christmas Special | Drifting snow and a soft string of lights |
| Special | Diwali Special | Fireworks in the night sky and glowing diyas |

Colours and surface treatments are design tokens in `webapp/themes.py`. How they are used, and each
theme's animation, is in `frontend/static/theme-effects.css`.

An accent colour can be chosen with the colour picker, typed as a code (`#0f766e`) or typed as a
CSS colour name (`teal`). It is previewed live before being applied. If a colour would be hard to
read on your theme, a slightly adjusted version is used for that purpose.

All background animation can be turned off with **Theme animations** on the Appearance tab, and is
always off if your device is set to reduce motion. Decoration sits behind cards and controls and is
hidden from screen readers.

## 9. Accessibility

- Works entirely from the keyboard, with a skip link, visible focus outlines and no keyboard traps.
- Semantic HTML with landmarks, one main heading per page and labelled controls.
- Form errors are listed at the top with links to the fields, and each field shows its own message.
- Success and error messages are announced to screen readers.
- Every chart has a text description with real figures, and the breakdown table gives exact values.
- Colour is never the only signal: amounts have signs, chart series have patterns or markers, and
  selected items are marked in words.
- Theme colours are checked against WCAG contrast ratios, including any custom accent.
- The marquee has a pause button, stops on hover, and does not move if reduced motion is requested.
- Layouts work on phones, tablets and desktops, with larger touch targets on touch screens.

## 10. AI assistant

A floating assistant appears on every signed-in page. It is beyond the CBSE syllabus and lives
entirely in the `chatbot*` modules. `core/` is not changed and only its existing read functions are
called.

**Setting it up.** Run `pip install -r requirements.txt`, create a key at
<https://aistudio.google.com/apikey>, put it after `GEMINI_API_KEY=` in `.env`, and restart. Until
then the application works normally and the assistant says it is not set up.

| Variable | Default |
|---|---|
| `GEMINI_API_KEY` | none; required, and kept on the server only |
| `GEMINI_CHAT_MODEL` | `gemini-3.8-flash` |
| `GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` |
| `GEMINI_STT_MODEL` | `gemini-3.5-transcribe` |

If Google reports a model as overloaded, the assistant says so and keeps your text. It never switches model on its
own. To use another current Gemini 3 model, change its name in `.env` and restart, for example
`GEMINI_CHAT_MODEL=gemini-3.5-flash-lite` or `GEMINI_TTS_MODEL=gemini-3.8-flash-lite-tts`.

**Local AI with Ollama.** Settings → AI Assistant → AI Provider offers three choices: **Gemini**
(the default), **Ollama**, which uses `llama3:latest` or `llama3.2:latest` on this computer and works
offline, and **Automatic**, which uses Gemini when it can be reached and Ollama otherwise. Start the
Ollama app first. Nothing is ever downloaded, and conversations and memories are shared by both
providers. Spoken replies and voice input still use Gemini. Ollama is expected at
`http://localhost:11434`; set `OLLAMA_URL` in `.env` only if yours runs elsewhere.

**How figures stay accurate.** The model has no database access. It can only request one of eight
fixed read-only reports in `chatbot_finance.py`, each already limited to the signed-in user. Pandas
works out every total, so the model quotes calculated numbers. It cannot add, change or delete records.

**Chatbot Settings** (in the sidebar) covers:

- **Identity:** name, built-in or uploaded avatar, and what it calls you.
- **Personality:** six presets plus optional custom instructions, which affect style only.
- **Voice:** spoken replies, 30 voices, speed and a preview.
- **Memory:** view, edit, delete or clear what it remembers, or turn memory off. Each memory shows
  whether you said it, it was seen in your transactions, or it is unconfirmed.
- **Privacy:** exactly what is and is not sent to Google.

**Privacy.** Your messages, recent conversation, relevant memories and figures from your records are
sent to Google's Gemini API. Your email, username and password are not. Requests are made with storage
turned off, card numbers and keys are removed from messages, and passwords, PINs and ID numbers are
never saved as memories. Recordings are held in memory only and sent once for transcription, with
storage turned off.

## 11. Academic concepts demonstrated

### Class XII Unit 1: Pandas and Matplotlib (`core/analysis.py`)

| Concept | Where it is used |
|---|---|
| Series from a **dictionary** | `summarise()`: `pd.Series({"Income": …, "Expense": …})` |
| Series from an **ndarray** | `summarise()`: `pd.Series(expense_amounts)`, then expenses above the 75th percentile |
| Series from a **scalar** | `make_bucket_table()`: a zero for every hour/day/month |
| Mathematical operations on Series | `zeros.add(…, fill_value=0)`, `Income - Expense`, `cumsum()` |
| head() / tail() | `get_top_expenses()` uses `head()`; `totals_by_name()` uses `tail()` |
| Selection, indexing, slicing | `.loc`, `.iloc`, column selection |
| DataFrame from a **list of dictionaries** | `make_dataframe()` (database rows), `make_export_csv()` |
| DataFrame from a **dictionary of Series** | `make_bucket_table()` |
| Reading CSV data | `read_import_csv()`: `pd.read_csv()` |
| Iterating | `iterrows()` in `get_top_expenses()`, `get_breakdown_rows()`, `read_import_csv()` |
| Add / delete / rename columns | add `signed_amount`, `bucket`, `Net`; `drop()` and `rename()` in `get_monthly_breakdown_rows()` |
| Add rows | `active.loc["Total"] = …` (breakdown total), the "Others" row in `totals_by_name()` |
| Boolean indexing | `df[df["transaction_type"] == "expense"]`, and the validity checks in `read_import_csv()` |
| Exporting CSV | `make_export_csv()`: `df.to_csv()` |
| Line plot | `chart_trend()` |
| Bar graph | `chart_income_vs_expense()`, `chart_expense_distribution()` |
| Histogram | `chart_expense_histogram()` |
| Pie chart (extra, beyond the syllabus) | `chart_pie()`, used by `chart_spent_vs_left()` and `chart_share_by_name()` |
| Title, labels, legend | every chart function |
| Saving plots | `save_chart()`: `figure.savefig()` |
| NumPy | `np.array()` from a list, `np.where()`, `np.argmax()`, `np.mean()`, `np.percentile()`, `np.arange()` |

### Class XII Unit 2: SQL (`core/database.py`)

| Concept | Where it is used |
|---|---|
| Connecting Python to SQL | `connect()`, `get_cursor()`: `libsql.connect()`, `execute()`, `fetchone()`, `fetchall()`, `commit()`, `rollback()` |
| CREATE TABLE, PRIMARY KEY, FOREIGN KEY, UNIQUE, CHECK | `CREATE_TABLES` |
| INSERT | `add_user()`, `add_transaction()`, `add_many_transactions()` |
| SELECT … WHERE, BETWEEN, IS NOT NULL | `get_transactions_between()`, `search_conditions()` |
| UPDATE | `update_transaction()` |
| DELETE, IN | `delete_transaction()`, `delete_several_transactions()` |
| SUM, COUNT(*), AVG, MAX, MIN | `get_totals_by_type()`, `get_account_overview()` |
| GROUP BY | `get_totals_by_type()`, `get_monthly_summary()`, `get_recurring_expenses()` |
| HAVING | `get_recurring_expenses()`: expenses paid two or more times |
| ORDER BY | all list queries |
| ROUND() | totals and averages; amounts on insert/update |
| LOWER(), UPPER(), TRIM() | case-insensitive login, cleaning names, grouping expense names |
| substr(), LENGTH() | description preview in the Transactions table |
| INSTR() | the search box |
| CURRENT_TIMESTAMP | `created_at` defaults, chatbot timestamps |
| strftime() for day, month and year | `get_monthly_summary()`, `get_account_overview()`, day names in `search_transactions()` |
| Equi-join | `get_account_overview()`: `users u, transactions t WHERE u.user_id = t.user_id` |

### The database

J.L. FinCore uses a Turso cloud database. Turso runs libSQL, which understands SQLite's SQL, so the
syllabus statements work with SQLite spellings (`LOWER()` for `LCASE()`, `substr()` for `LEFT()`,
`strftime()` for `MONTH()`/`YEAR()`). The address and token are read from `TURSO_DATABASE_URL` and
`TURSO_AUTH_TOKEN`. All connection code and all SQL for users and transactions are in
`core/database.py`, written with `libsql` and `?` placeholders. The Turso dashboard's SQL shell can
show the tables and run the same queries during the practical.

`webapp/customization.py` and `webapp/chatbot_store.py` keep settings and assistant data in the same
database. They use `get_cursor()` from `core/database.py`, so there is only one connection setup.

### SQL syllabus functions the application does not need

These are not used because nothing in a finance tracker needs them:

```sql
SELECT POWER(1.08, 5);                      -- growth factor of 8% for 5 years  -> 1.4693...
SELECT MOD(17, 5);                          -- remainder                         -> 2
SELECT LTRIM('  Rent'), RTRIM('Rent  ');    -- remove spaces from one side
SELECT RIGHT('Electricity', 4);             -- last 4 characters                 -> 'city'
SELECT MID('Groceries', 1, 4);              -- part of a text                    -> 'Groc'
SELECT DATE(NOW()), DAY(NOW());
```

### Class XI concepts

Variables and data types, operators, `if/elif/else`, `for` and `while` loops, lists, dictionaries,
functions, and NumPy arrays created from lists.

## 12. Security

- Passwords hashed with Werkzeug (scrypt); plain-text passwords are never stored.
- Session-based login with signed, HTTP-only, SameSite cookies, reset at each login.
- Maths CAPTCHA on sign-in. Only a keyed hash of the answer is kept, and each question works once.
- CSRF token on every form. All SQL uses parameterised queries.
- Every query on financial records and preferences uses the signed-in user's id.
- Uploaded data files are read in memory, never saved and never executed.
- Uploaded images are decoded, cropped and re-encoded with Pillow, so the stored file is always a
  fresh image. Images are kept in the database and served only to their owner. No file paths are involved.
- Content-Security-Policy and other security headers; private pages are not cached.
- The assistant's API key stays on the server. Its requests are signed-in, CSRF-protected, rate limited
  and limited to the user's own data. Replies are built as page elements, never inserted as HTML.

## 13. Setup and running on Windows

The project uses the **existing** Python 3.12 virtual environment in `venv/`. Run these commands in
PowerShell from the project folder.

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

**3. Create the Turso database**

Create a database in the Turso dashboard (or with `turso db create fincore`), then copy its URL
(`libsql://...turso.io`) and create an auth token (`turso db tokens create fincore`).

You do not need to create any tables yourself. When J.L. FinCore starts, it creates every table if it
does not exist yet. Existing records are never deleted.

**4. Configure environment variables**

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set:

| Variable | Value |
|---|---|
| `TURSO_DATABASE_URL` | the database URL, `libsql://<database>-<organisation>.turso.io` |
| `TURSO_AUTH_TOKEN` | the database auth token |
| `SECRET_KEY` | a long random string: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `SESSION_COOKIE_SECURE` | `false` |
| `TIMEZONE_OFFSET_MINUTES` | `330` for India (UTC+5:30) |
| `FLASK_DEBUG` | `true` only while developing |
| `GEMINI_API_KEY` | your Gemini key, for the assistant (see section 10) |

`.env` is listed in `.gitignore`, so it is not committed.

**5. Copy records from the old local MySQL database (once, optional)**

If you used the earlier version of J.L. FinCore with local MySQL, keep `MYSQL_PASSWORD` in `.env`, make
sure `mysql-connector-python` is still installed, and run:

```powershell
python migrate_mysql_to_turso.py
```

It only reads MySQL, copies users, transactions, settings, conversations and memories into Turso, and
skips anything already copied, so it is safe to run again. Afterwards `MYSQL_PASSWORD` can be removed.

**6. Start the application**

```powershell
python -m webapp.app
```

Or double-click `run_local.bat`. Then open <http://127.0.0.1:5000>. The database is in the cloud, so an
internet connection is needed.

**7. Deploy on Render**

Create a Render **Web Service** from the repository (runtime Python; `.python-version` selects 3.12):

| Setting | Value |
|---|---|
| Build command | `pip install -r requirements.txt` |
| Start command | `gunicorn webapp.app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 180` |

In **Environment**, add `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `SECRET_KEY`, `SESSION_COOKIE_SECURE=true`,
`TIMEZONE_OFFSET_MINUTES`, and the `GEMINI_*` variables. The local Ollama provider is not available on Render.

## 14. License

MIT. See [LICENSE](LICENSE).
