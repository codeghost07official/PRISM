"""
PRISM - Academic File 1 of 2: DATABASE (SQL)
=============================================

All SQL used by PRISM lives in this file.

CBSE Class XII, Unit 2 - "Database Query using SQL" (and Class XI, Unit 3)
--------------------------------------------------------------------------
Concepts demonstrated here:
    * Relational model  - two related tables: users (parent) and transactions (child)
    * Keys              - PRIMARY KEY, FOREIGN KEY, UNIQUE (candidate/alternate keys)
    * DDL               - CREATE TABLE, CREATE INDEX
    * DML               - INSERT, UPDATE, DELETE
    * DQL               - SELECT ... FROM ... WHERE, BETWEEN, IS NULL / IS NOT NULL
    * Aggregates        - SUM(), COUNT(), COUNT(*), AVG(), MAX(), MIN()
    * Grouping/sorting  - GROUP BY, HAVING, ORDER BY
    * Math functions    - ROUND()   (POWER() and MOD() are not needed by a
                          finance app - see README, "SQL functions not used")
    * Text functions    - LOWER(), UPPER(), TRIM(), LEFT(), LENGTH()
                          and STRPOS() (PostgreSQL's version of MySQL's INSTR())
    * Date functions    - NOW(), EXTRACT(MONTH/YEAR ...), TO_CHAR() for month/day names
    * Equi-join         - users JOIN transactions ON users.user_id = transactions.user_id

IMPORTANT - PostgreSQL vs MySQL
-------------------------------
The CBSE syllabus uses MySQL, but PRISM uses PostgreSQL (hosted on Neon) so it can
be deployed for free. Most SQL is identical. Where PostgreSQL differs, the MySQL
form is written in a comment next to the query:

    MySQL                          PostgreSQL (used here)
    -----------------------------  -----------------------------------------
    INT AUTO_INCREMENT             SERIAL
    UCASE(x) / LCASE(x)            UPPER(x) / LOWER(x)
    INSTR(text, part)              STRPOS(text, part)
    MID(text, start, len)          SUBSTRING(text FROM start FOR len)
    MONTH(d) / YEAR(d) / DAY(d)    EXTRACT(MONTH FROM d) / EXTRACT(YEAR ...) ...
    MONTHNAME(d) / DAYNAME(d)      TO_CHAR(d, 'Month') / TO_CHAR(d, 'Day')

Security: every query uses placeholders (%s). Values are passed separately to the
database driver, so user input can never change the SQL itself (no SQL injection).
Every query on the transactions table also filters by user_id, so a user can only
ever read or change their OWN records.
"""

import os
import threading
import time
from contextlib import contextmanager

import psycopg2
import psycopg2.extras


# ---------------------------------------------------------------------------
# 1. CONNECTION
# ---------------------------------------------------------------------------

# Opening a connection to a cloud database is slow (over a second), so PRISM
# opens one connection and keeps using it. The lock lets only one query use it
# at a time.
SECONDS_BEFORE_RECHECK = 60
_connection = None
_last_used = 0
_lock = threading.Lock()


def _get_connection():
    """Return the open connection, or open a new one if it has closed.

    Neon closes connections that stay idle, so a connection that has not been
    used for a while is tested with a small query first.
    """
    global _connection
    if _connection is not None and not _connection.closed:
        if time.time() - _last_used < SECONDS_BEFORE_RECHECK:
            return _connection
        try:
            with _connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            return _connection
        except psycopg2.Error:
            _connection.close()

    _connection = psycopg2.connect(os.environ["DATABASE_URL"], connect_timeout=10)
    _connection.autocommit = True  # each query is saved at once (no extra COMMIT trip)
    return _connection


@contextmanager
def get_cursor():
    """Give back a cursor that returns every row as a dictionary, e.g.
        {"transaction_id": 1, "transaction_name": "Salary", "amount": 50000.00, ...}
    A list of such dictionaries can be turned straight into a Pandas DataFrame.
    """
    global _last_used
    with _lock:
        connection = _get_connection()
        _last_used = time.time()
        with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            yield cursor


# ---------------------------------------------------------------------------
# 2. CREATING THE TABLES (DDL)
# ---------------------------------------------------------------------------

CREATE_TABLES = """
CREATE TABLE IF NOT EXISTS users (
    user_id       SERIAL PRIMARY KEY,               -- MySQL: INT AUTO_INCREMENT PRIMARY KEY
    username      VARCHAR(30)  NOT NULL UNIQUE,     -- alternate key
    email         VARCHAR(120) NOT NULL UNIQUE,     -- alternate key
    password_hash VARCHAR(255) NOT NULL,            -- only the hash is stored, never the password
    created_at    TIMESTAMP    NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS transactions (
    transaction_id   SERIAL PRIMARY KEY,
    user_id          INTEGER       NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    transaction_name VARCHAR(100)  NOT NULL,
    amount           NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    transaction_type VARCHAR(7)    NOT NULL CHECK (transaction_type IN ('income', 'expense')),
    transaction_date DATE          NOT NULL,
    transaction_time TIME          NOT NULL,
    description      VARCHAR(500),
    created_at       TIMESTAMP     NOT NULL DEFAULT NOW()
);

-- Almost every query looks up "this user's transactions between two dates",
-- so one index on (user_id, transaction_date) makes those queries fast.
CREATE INDEX IF NOT EXISTS idx_transactions_user_date
    ON transactions (user_id, transaction_date);
"""


def create_tables():
    """Create both tables (only if they do not already exist)."""
    with get_cursor() as cursor:
        cursor.execute(CREATE_TABLES)


# ---------------------------------------------------------------------------
# 3. USERS TABLE
# ---------------------------------------------------------------------------

def add_user(username, email, password_hash):
    """INSERT a new user. The UNIQUE constraints reject a repeated username or email.

    TRIM() and LOWER() clean the text inside SQL itself, so 'Riya@Mail.com '
    and 'riya@mail.com' are treated as the same email address.
    """
    with get_cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO users (username, email, password_hash)
            VALUES (LOWER(TRIM(%s)), LOWER(TRIM(%s)), %s)
            """,
            (username, email, password_hash),
        )


def find_user_for_login(username_or_email):
    """SELECT one user by username OR email (case-insensitive)."""
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT user_id, username, password_hash
            FROM users
            WHERE username = LOWER(TRIM(%s)) OR email = LOWER(TRIM(%s))
            """,
            (username_or_email, username_or_email),
        )
        return cursor.fetchone()


def get_account_overview(user_id):
    """EQUI-JOIN of users and transactions.

    Joins the two tables on their common column (user_id) to show, for one
    user: the date they joined, how many transactions they have, and the date
    of their first and latest record.

    Because it is an equi-join, a user with NO transactions returns no row,
    so the function returns None in that case.
    """
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT TO_CHAR(u.created_at, 'DD Mon YYYY')  AS member_since,
                   COUNT(*)                              AS total_transactions,
                   MIN(t.transaction_date)               AS first_date,
                   MAX(t.transaction_date)               AS last_date
            FROM users u, transactions t
            WHERE u.user_id = t.user_id          -- the equi-join condition
              AND u.user_id = %s
            GROUP BY u.created_at
            """,
            (user_id,),
        )
        return cursor.fetchone()


# ---------------------------------------------------------------------------
# 4. TRANSACTIONS TABLE - INSERT / UPDATE / DELETE (DML)
# ---------------------------------------------------------------------------

INSERT_TRANSACTION = """
INSERT INTO transactions
    (user_id, transaction_name, amount, transaction_type,
     transaction_date, transaction_time, description)
VALUES (%s, TRIM(%s), ROUND(%s::NUMERIC, 2), %s, %s, %s, NULLIF(TRIM(%s), ''))
"""


def add_transaction(user_id, transaction_name, amount, transaction_type,
                    transaction_date, transaction_time, description):
    """INSERT one income or expense record."""
    with get_cursor() as cursor:
        cursor.execute(INSERT_TRANSACTION, (user_id, transaction_name, amount, transaction_type,
                                            transaction_date, transaction_time, description))


def add_many_transactions(user_id, records):
    """INSERT many records at once (used by CSV import).

    records is a list of tuples: (name, amount, type, date, time, description)
    All rows are sent together, so either all of them are saved or none are.
    """
    rows = [(user_id,) + record for record in records]
    with get_cursor() as cursor:
        psycopg2.extras.execute_batch(cursor, INSERT_TRANSACTION, rows, page_size=len(rows))


def update_transaction(user_id, transaction_id, transaction_name, amount, transaction_type,
                       transaction_date, transaction_time, description):
    """UPDATE a record. The WHERE clause checks BOTH the transaction_id and the
    user_id, so a user can never change somebody else's record.
    Returns True if a row was changed."""
    with get_cursor() as cursor:
        cursor.execute(
            """
            UPDATE transactions
            SET transaction_name = TRIM(%s),
                amount           = ROUND(%s::NUMERIC, 2),
                transaction_type = %s,
                transaction_date = %s,
                transaction_time = %s,
                description      = NULLIF(TRIM(%s), '')
            WHERE transaction_id = %s AND user_id = %s
            """,
            (transaction_name, amount, transaction_type, transaction_date, transaction_time,
             description, transaction_id, user_id),
        )
        return cursor.rowcount == 1


def delete_transaction(user_id, transaction_id):
    """DELETE one record that belongs to this user. Returns True if deleted."""
    with get_cursor() as cursor:
        cursor.execute(
            "DELETE FROM transactions WHERE transaction_id = %s AND user_id = %s",
            (transaction_id, user_id),
        )
        return cursor.rowcount == 1


# ---------------------------------------------------------------------------
# 5. TRANSACTIONS TABLE - QUERIES (SELECT)
# ---------------------------------------------------------------------------

def _search_conditions(user_id, transaction_type, search):
    """Build the WHERE part shared by search_transactions() and
    count_transactions(). Only fixed SQL text is added here - the user's
    search words always travel separately as parameters."""
    conditions = ["user_id = %s"]
    params = [user_id]
    if transaction_type:
        conditions.append("transaction_type = %s")
        params.append(transaction_type)
    if search:
        # STRPOS(text, part) > 0 means "part is found inside text".
        # MySQL equivalent: INSTR(LCASE(transaction_name), LCASE(%s)) > 0
        conditions.append(
            "(STRPOS(LOWER(transaction_name), LOWER(%s)) > 0"
            " OR (description IS NOT NULL AND STRPOS(LOWER(description), LOWER(%s)) > 0))"
        )
        params.extend([search, search])
    return " AND ".join(conditions), params


def search_transactions(user_id, transaction_type, search, limit, offset):
    """SELECT the user's records for the Transactions table, newest first,
    optionally filtered by type and by a search word.

    LEFT() and LENGTH() prepare a short preview of long descriptions.
    TO_CHAR(date, 'Dy') gives the short day name (MySQL: LEFT(DAYNAME(date), 3)).
    """
    where_sql, params = _search_conditions(user_id, transaction_type, search)
    with get_cursor() as cursor:
        cursor.execute(
            f"""
            SELECT transaction_id, transaction_name, amount, transaction_type,
                   transaction_date, transaction_time, description,
                   TO_CHAR(transaction_date, 'Dy')  AS day_name,
                   LEFT(description, 60)            AS description_preview,
                   LENGTH(description) > 60         AS description_is_long
            FROM transactions
            WHERE {where_sql}
            ORDER BY transaction_date DESC, transaction_time DESC, transaction_id DESC
            LIMIT %s OFFSET %s
            """,
            params + [limit, offset],
        )
        return cursor.fetchall()


def count_transactions(user_id, transaction_type, search):
    """COUNT(*) of the records matching the same filters (for page numbers)."""
    where_sql, params = _search_conditions(user_id, transaction_type, search)
    with get_cursor() as cursor:
        cursor.execute(f"SELECT COUNT(*) AS total FROM transactions WHERE {where_sql}", params)
        return cursor.fetchone()["total"]


def get_recent_transactions(user_id, how_many):
    """SELECT the latest few records, sorted with ORDER BY ... DESC."""
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT transaction_name, amount, transaction_type,
                   transaction_date, transaction_time
            FROM transactions
            WHERE user_id = %s
            ORDER BY transaction_date DESC, transaction_time DESC, transaction_id DESC
            LIMIT %s
            """,
            (user_id, how_many),
        )
        return cursor.fetchall()


def get_transactions_between(user_id, start_date, end_date):
    """SELECT every record of the user between two dates (both included).

    Used for analytics (the rows become a Pandas DataFrame) and for CSV export.
    """
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT transaction_id, transaction_name, amount, transaction_type,
                   transaction_date, transaction_time, description
            FROM transactions
            WHERE user_id = %s
              AND transaction_date BETWEEN %s AND %s
            ORDER BY transaction_date, transaction_time, transaction_id
            """,
            (user_id, start_date, end_date),
        )
        return cursor.fetchall()


def get_totals_by_type(user_id):
    """All-time totals for the dashboard cards using AGGREGATE functions
    and GROUP BY. Returns one row per type, e.g.
        {"transaction_type": "income", "total": 85000.00, "entries": 4,
         "average": 21250.00, "largest": 50000.00}
    """
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT transaction_type,
                   ROUND(SUM(amount), 2)  AS total,
                   COUNT(*)               AS entries,
                   ROUND(AVG(amount), 2)  AS average,
                   MAX(amount)            AS largest
            FROM transactions
            WHERE user_id = %s
            GROUP BY transaction_type
            """,
            (user_id,),
        )
        return cursor.fetchall()


def get_monthly_summary(user_id, year):
    """Month-by-month income and expense for one year.

    Shows DATE functions together with GROUP BY and ORDER BY:
        EXTRACT(MONTH FROM d)  -> MySQL: MONTH(d)
        TO_CHAR(d, 'Month')    -> MySQL: MONTHNAME(d)
        EXTRACT(YEAR FROM d)   -> MySQL: YEAR(d)
    """
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT EXTRACT(MONTH FROM transaction_date)::INT   AS month_number,
                   TRIM(TO_CHAR(transaction_date, 'Month'))    AS month_name,
                   ROUND(SUM(CASE WHEN transaction_type = 'income'
                                  THEN amount ELSE 0 END), 2)  AS income,
                   ROUND(SUM(CASE WHEN transaction_type = 'expense'
                                  THEN amount ELSE 0 END), 2)  AS expense
            FROM transactions
            WHERE user_id = %s
              AND EXTRACT(YEAR FROM transaction_date) = %s
            GROUP BY month_number, month_name
            ORDER BY month_number
            """,
            (user_id, year),
        )
        return cursor.fetchall()


def get_recurring_expenses(user_id, start_date, end_date):
    """Expenses that were paid at least twice in the period.

    HAVING filters GROUPS (after GROUP BY), whereas WHERE filters ROWS.
    UPPER() shows the name in capitals only for grouping, so 'Rent' and 'rent'
    are counted as the same expense.
    """
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT UPPER(TRIM(transaction_name))  AS name,
                   COUNT(*)                       AS times_paid,
                   ROUND(SUM(amount), 2)          AS total_spent,
                   ROUND(AVG(amount), 2)          AS average_amount
            FROM transactions
            WHERE user_id = %s
              AND transaction_type = 'expense'
              AND transaction_date BETWEEN %s AND %s
            GROUP BY UPPER(TRIM(transaction_name))
            HAVING COUNT(*) >= 2
            ORDER BY total_spent DESC
            """,
            (user_id, start_date, end_date),
        )
        return cursor.fetchall()
