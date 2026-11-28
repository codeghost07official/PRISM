import os
import threading
from calendar import month_name
from contextlib import contextmanager
from datetime import date, datetime, time, timezone
from decimal import Decimal

import libsql

MONEY_COLUMNS = ("amount", "total", "average", "largest", "income", "expense", "total_spent", "average_amount")
DATE_COLUMNS = ("transaction_date", "first_date", "last_date")
STAMP_COLUMNS = ("created_at", "updated_at")


saved = threading.local()


class DatabaseError(Exception):
    pass


def connect():
    return libsql.connect(
        database=os.environ.get("TURSO_DATABASE_URL", ""),
        auth_token=os.environ.get("TURSO_AUTH_TOKEN", ""),
    )


def to_database_value(value):
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int) and not -2**31 <= value < 2**31:
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.strftime("%H:%M:%S")
    return value


def to_python_row(row):
    for column, value in row.items():
        if value is None or not isinstance(value, (str, float)):
            continue
        if column in MONEY_COLUMNS and isinstance(value, float):
            row[column] = Decimal(str(round(value, 2)))
        elif column in DATE_COLUMNS and isinstance(value, str):
            row[column] = date.fromisoformat(value[:10])
        elif column == "transaction_time" and isinstance(value, str):
            row[column] = time.fromisoformat(value)
        elif column in STAMP_COLUMNS and isinstance(value, str):
            row[column] = datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
    return row


class Cursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None
        self.lastrowid = None
        self.rowcount = -1

    def execute(self, sql, params=()):
        values = tuple(to_database_value(value) for value in params)
        try:
            self.result = self.connection.execute(sql, values)
        except Exception as error:
            raise DatabaseError(str(error)) from error
        self.lastrowid = self.result.lastrowid
        self.rowcount = self.result.rowcount

    def executemany(self, sql, rows):
        for row in rows:
            self.execute(sql, row)

    def fetchall(self):
        names = [column[0] for column in self.result.description or ()]
        return [to_python_row(dict(zip(names, row))) for row in self.result.fetchall()]

    def fetchone(self):
        rows = self.fetchall()
        return rows[0] if rows else None


def commit(connection):
    try:
        connection.commit()
    except Exception as error:
        raise DatabaseError(str(error)) from error


def open_connection():
    connection = getattr(saved, "connection", None)
    if connection is None:
        try:
            connection = connect()
        except Exception as error:
            raise DatabaseError(str(error)) from error
        Cursor(connection).execute("PRAGMA foreign_keys = ON")
        saved.connection = connection
    return connection


def close_connection():
    connection = getattr(saved, "connection", None)
    saved.connection = None
    if connection is not None:
        try:
            connection.rollback()
            connection.close()
        except Exception:
            pass


@contextmanager
def get_cursor():
    connection = open_connection()
    try:
        yield Cursor(connection)
        commit(connection)
    except Exception:
        close_connection()
        raise


CREATE_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
        username      VARCHAR(30)  NOT NULL UNIQUE,
        email         VARCHAR(120) NOT NULL UNIQUE,
        password_hash VARCHAR(255) NOT NULL,
        created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS transactions (
        transaction_id   INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id          INTEGER       NOT NULL,
        transaction_name VARCHAR(100)  NOT NULL,
        amount           REAL          NOT NULL CHECK (amount > 0),
        transaction_type VARCHAR(7)    NOT NULL CHECK (transaction_type IN ('income', 'expense')),
        transaction_date DATE          NOT NULL,
        transaction_time TIME          NOT NULL,
        description      VARCHAR(500),
        created_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_transactions_user_date ON transactions (user_id, transaction_date)",
]


def create_tables():
    with get_cursor() as cursor:
        for statement in CREATE_TABLES:
            cursor.execute(statement)


def add_user(username, email, password_hash):
    with get_cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO users (username, email, password_hash)
            VALUES (LOWER(TRIM(?)), LOWER(TRIM(?)), ?)
            """,
            (username, email, password_hash),
        )


def find_user_for_login(username_or_email):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT user_id, username, password_hash
            FROM users
            WHERE username = LOWER(TRIM(?)) OR email = LOWER(TRIM(?))
            """,
            (username_or_email, username_or_email),
        )
        return cursor.fetchone()


def get_account_overview(user_id):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT CAST(strftime('%d', u.created_at) AS INTEGER) || ' ' ||
                   substr('JanFebMarAprMayJunJulAugSepOctNovDec', strftime('%m', u.created_at) * 3 - 2, 3) || ' ' ||
                   strftime('%Y', u.created_at)  AS member_since,
                   COUNT(*)                     AS total_transactions,
                   MIN(t.transaction_date)      AS first_date,
                   MAX(t.transaction_date)      AS last_date
            FROM users u, transactions t
            WHERE u.user_id = t.user_id
              AND u.user_id = ?
            GROUP BY u.created_at
            """,
            (user_id,),
        )
        return cursor.fetchone()


INSERT_TRANSACTION = """
INSERT INTO transactions
    (user_id, transaction_name, amount, transaction_type,
     transaction_date, transaction_time, description)
VALUES (?, TRIM(?), ROUND(?, 2), ?, ?, ?, NULLIF(TRIM(?), ''))
"""


def add_transaction(user_id, transaction_name, amount, transaction_type,
                    transaction_date, transaction_time, description):
    with get_cursor() as cursor:
        cursor.execute(INSERT_TRANSACTION, (user_id, transaction_name, amount, transaction_type,
                                            transaction_date, transaction_time, description))


def add_many_transactions(user_id, records):
    rows = [(user_id,) + record for record in records]
    with get_cursor() as cursor:
        cursor.executemany(INSERT_TRANSACTION, rows)


def update_transaction(user_id, transaction_id, transaction_name, amount, transaction_type,
                       transaction_date, transaction_time, description):
    with get_cursor() as cursor:
        cursor.execute(
            """
            UPDATE transactions
            SET transaction_name = TRIM(?),
                amount           = ROUND(?, 2),
                transaction_type = ?,
                transaction_date = ?,
                transaction_time = ?,
                description      = NULLIF(TRIM(?), '')
            WHERE transaction_id = ? AND user_id = ?
            """,
            (transaction_name, amount, transaction_type, transaction_date, transaction_time,
             description, transaction_id, user_id),
        )
        return cursor.rowcount == 1


def delete_transaction(user_id, transaction_id):
    with get_cursor() as cursor:
        cursor.execute(
            "DELETE FROM transactions WHERE transaction_id = ? AND user_id = ?",
            (transaction_id, user_id),
        )
        return cursor.rowcount == 1


def delete_several_transactions(user_id, transaction_ids):
    placeholders = ", ".join(["?"] * len(transaction_ids))
    with get_cursor() as cursor:
        cursor.execute(
            f"DELETE FROM transactions WHERE user_id = ? AND transaction_id IN ({placeholders})",
            [user_id] + list(transaction_ids),
        )
        return cursor.rowcount


def search_conditions(user_id, transaction_type, search):
    conditions = ["user_id = ?"]
    params = [user_id]
    if transaction_type:
        conditions.append("transaction_type = ?")
        params.append(transaction_type)
    if search:
        conditions.append(
            "(INSTR(LOWER(transaction_name), LOWER(?)) > 0"
            " OR (description IS NOT NULL AND INSTR(LOWER(description), LOWER(?)) > 0))"
        )
        params.extend([search, search])
    return " AND ".join(conditions), params


def search_transactions(user_id, transaction_type, search, limit, offset):
    where_sql, params = search_conditions(user_id, transaction_type, search)
    with get_cursor() as cursor:
        cursor.execute(
            f"""
            SELECT transaction_id, transaction_name, amount, transaction_type,
                   transaction_date, transaction_time, description,
                   substr('SunMonTueWedThuFriSat', strftime('%w', transaction_date) * 3 + 1, 3) AS day_name,
                   substr(description, 1, 60)          AS description_preview,
                   LENGTH(description) > 60            AS description_is_long
            FROM transactions
            WHERE {where_sql}
            ORDER BY transaction_date DESC, transaction_time DESC, transaction_id DESC
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset],
        )
        return cursor.fetchall()


def count_transactions(user_id, transaction_type, search):
    where_sql, params = search_conditions(user_id, transaction_type, search)
    with get_cursor() as cursor:
        cursor.execute(f"SELECT COUNT(*) AS total FROM transactions WHERE {where_sql}", params)
        return cursor.fetchone()["total"]


def get_recent_transactions(user_id, how_many):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT transaction_name, amount, transaction_type,
                   transaction_date, transaction_time
            FROM transactions
            WHERE user_id = ?
            ORDER BY transaction_date DESC, transaction_time DESC, transaction_id DESC
            LIMIT ?
            """,
            (user_id, how_many),
        )
        return cursor.fetchall()


def get_transactions_between(user_id, start_date, end_date):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT transaction_id, transaction_name, amount, transaction_type,
                   transaction_date, transaction_time, description
            FROM transactions
            WHERE user_id = ?
              AND transaction_date BETWEEN ? AND ?
            ORDER BY transaction_date, transaction_time, transaction_id
            """,
            (user_id, start_date, end_date),
        )
        return cursor.fetchall()


def get_totals_by_type(user_id):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT transaction_type,
                   ROUND(SUM(amount), 2)  AS total,
                   COUNT(*)               AS entries,
                   ROUND(AVG(amount), 2)  AS average,
                   MAX(amount)            AS largest
            FROM transactions
            WHERE user_id = ?
            GROUP BY transaction_type
            """,
            (user_id,),
        )
        return cursor.fetchall()


def get_monthly_summary(user_id, year):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT CAST(strftime('%m', transaction_date) AS INTEGER)  AS month_number,
                   ROUND(SUM(CASE WHEN transaction_type = 'income'
                                  THEN amount ELSE 0 END), 2)  AS income,
                   ROUND(SUM(CASE WHEN transaction_type = 'expense'
                                  THEN amount ELSE 0 END), 2)  AS expense
            FROM transactions
            WHERE user_id = ?
              AND CAST(strftime('%Y', transaction_date) AS INTEGER) = ?
            GROUP BY month_number
            ORDER BY month_number
            """,
            (user_id, year),
        )
        rows = cursor.fetchall()
    for row in rows:
        row["month_name"] = month_name[row["month_number"]]
    return rows


def get_recurring_expenses(user_id, start_date, end_date):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT UPPER(TRIM(transaction_name))  AS name,
                   COUNT(*)                       AS times_paid,
                   ROUND(SUM(amount), 2)          AS total_spent,
                   ROUND(AVG(amount), 2)          AS average_amount
            FROM transactions
            WHERE user_id = ?
              AND transaction_type = 'expense'
              AND transaction_date BETWEEN ? AND ?
            GROUP BY name
            HAVING COUNT(*) >= 2
            ORDER BY total_spent DESC
            """,
            (user_id, start_date, end_date),
        )
        return cursor.fetchall()
