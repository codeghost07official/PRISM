import os
from contextlib import contextmanager
from datetime import datetime, timedelta

import mysql.connector

HOST = "localhost"
USER = "root"
DATABASE_NAME = "Prism"


def connect(use_database=True):
    return mysql.connector.connect(
        host=HOST,
        user=USER,
        password=os.environ.get("MYSQL_PASSWORD", ""),
        database=DATABASE_NAME if use_database else None,
        charset="utf8mb4",
        autocommit=True,
        client_flags=[mysql.connector.ClientFlag.FOUND_ROWS],
    )


@contextmanager
def get_cursor():
    connection = connect()
    cursor = connection.cursor(dictionary=True)
    try:
        yield cursor
    finally:
        cursor.close()
        connection.close()


def to_clock_times(rows):
    for row in rows:
        value = row.get("transaction_time")
        if isinstance(value, timedelta):
            row["transaction_time"] = (datetime.min + value).time()
    return rows


def create_database():
    connection = connect(use_database=False)
    cursor = connection.cursor()
    cursor.execute(f"CREATE DATABASE IF NOT EXISTS {DATABASE_NAME} CHARACTER SET utf8mb4")
    cursor.close()
    connection.close()


CREATE_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id       INT AUTO_INCREMENT PRIMARY KEY,
        username      VARCHAR(30)  NOT NULL UNIQUE,
        email         VARCHAR(120) NOT NULL UNIQUE,
        password_hash VARCHAR(255) NOT NULL,
        created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS transactions (
        transaction_id   INT AUTO_INCREMENT PRIMARY KEY,
        user_id          INT           NOT NULL,
        transaction_name VARCHAR(100)  NOT NULL,
        amount           DECIMAL(12,2) NOT NULL CHECK (amount > 0),
        transaction_type VARCHAR(7)    NOT NULL CHECK (transaction_type IN ('income', 'expense')),
        transaction_date DATE          NOT NULL,
        transaction_time TIME          NOT NULL,
        description      VARCHAR(500),
        created_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
        INDEX idx_transactions_user_date (user_id, transaction_date)
    )
    """,
]


def create_tables():
    create_database()
    with get_cursor() as cursor:
        for statement in CREATE_TABLES:
            cursor.execute(statement)


def add_user(username, email, password_hash):
    with get_cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO users (username, email, password_hash)
            VALUES (LCASE(TRIM(%s)), LCASE(TRIM(%s)), %s)
            """,
            (username, email, password_hash),
        )


def find_user_for_login(username_or_email):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT user_id, username, password_hash
            FROM users
            WHERE username = LCASE(TRIM(%s)) OR email = LCASE(TRIM(%s))
            """,
            (username_or_email, username_or_email),
        )
        return cursor.fetchone()


def get_account_overview(user_id):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT CONCAT(DAY(u.created_at), ' ', LEFT(MONTHNAME(u.created_at), 3), ' ',
                          YEAR(u.created_at))   AS member_since,
                   COUNT(*)                     AS total_transactions,
                   MIN(t.transaction_date)      AS first_date,
                   MAX(t.transaction_date)      AS last_date
            FROM users u, transactions t
            WHERE u.user_id = t.user_id
              AND u.user_id = %s
            GROUP BY u.created_at
            """,
            (user_id,),
        )
        return cursor.fetchone()


INSERT_TRANSACTION = """
INSERT INTO transactions
    (user_id, transaction_name, amount, transaction_type,
     transaction_date, transaction_time, description)
VALUES (%s, TRIM(%s), ROUND(%s, 2), %s, %s, %s, NULLIF(TRIM(%s), ''))
"""


def add_transaction(user_id, transaction_name, amount, transaction_type,
                    transaction_date, transaction_time, description):
    with get_cursor() as cursor:
        cursor.execute(INSERT_TRANSACTION, (user_id, transaction_name, amount, transaction_type,
                                            transaction_date, transaction_time, description))


def add_many_transactions(user_id, records):
    rows = [(user_id,) + record for record in records]
    with get_cursor() as cursor:
        cursor.execute("START TRANSACTION")
        try:
            cursor.executemany(INSERT_TRANSACTION, rows)
        except mysql.connector.Error:
            cursor.execute("ROLLBACK")
            raise
        cursor.execute("COMMIT")


def update_transaction(user_id, transaction_id, transaction_name, amount, transaction_type,
                       transaction_date, transaction_time, description):
    with get_cursor() as cursor:
        cursor.execute(
            """
            UPDATE transactions
            SET transaction_name = TRIM(%s),
                amount           = ROUND(%s, 2),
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
    with get_cursor() as cursor:
        cursor.execute(
            "DELETE FROM transactions WHERE transaction_id = %s AND user_id = %s",
            (transaction_id, user_id),
        )
        return cursor.rowcount == 1


def delete_several_transactions(user_id, transaction_ids):
    placeholders = ", ".join(["%s"] * len(transaction_ids))
    with get_cursor() as cursor:
        cursor.execute(
            f"DELETE FROM transactions WHERE user_id = %s AND transaction_id IN ({placeholders})",
            [user_id] + list(transaction_ids),
        )
        return cursor.rowcount


def search_conditions(user_id, transaction_type, search):
    conditions = ["user_id = %s"]
    params = [user_id]
    if transaction_type:
        conditions.append("transaction_type = %s")
        params.append(transaction_type)
    if search:
        conditions.append(
            "(INSTR(LCASE(transaction_name), LCASE(%s)) > 0"
            " OR (description IS NOT NULL AND INSTR(LCASE(description), LCASE(%s)) > 0))"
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
                   LEFT(DAYNAME(transaction_date), 3)  AS day_name,
                   LEFT(description, 60)               AS description_preview,
                   LENGTH(description) > 60            AS description_is_long
            FROM transactions
            WHERE {where_sql}
            ORDER BY transaction_date DESC, transaction_time DESC, transaction_id DESC
            LIMIT %s OFFSET %s
            """,
            params + [limit, offset],
        )
        return to_clock_times(cursor.fetchall())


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
            WHERE user_id = %s
            ORDER BY transaction_date DESC, transaction_time DESC, transaction_id DESC
            LIMIT %s
            """,
            (user_id, how_many),
        )
        return to_clock_times(cursor.fetchall())


def get_transactions_between(user_id, start_date, end_date):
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
        return to_clock_times(cursor.fetchall())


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
            WHERE user_id = %s
            GROUP BY transaction_type
            """,
            (user_id,),
        )
        return cursor.fetchall()


def get_monthly_summary(user_id, year):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT MONTH(transaction_date)      AS month_number,
                   MONTHNAME(transaction_date)  AS month_name,
                   ROUND(SUM(CASE WHEN transaction_type = 'income'
                                  THEN amount ELSE 0 END), 2)  AS income,
                   ROUND(SUM(CASE WHEN transaction_type = 'expense'
                                  THEN amount ELSE 0 END), 2)  AS expense
            FROM transactions
            WHERE user_id = %s
              AND YEAR(transaction_date) = %s
            GROUP BY month_number, month_name
            ORDER BY month_number
            """,
            (user_id, year),
        )
        return cursor.fetchall()


def get_recurring_expenses(user_id, start_date, end_date):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT UCASE(TRIM(transaction_name))  AS name,
                   COUNT(*)                       AS times_paid,
                   ROUND(SUM(amount), 2)          AS total_spent,
                   ROUND(AVG(amount), 2)          AS average_amount
            FROM transactions
            WHERE user_id = %s
              AND transaction_type = 'expense'
              AND transaction_date BETWEEN %s AND %s
            GROUP BY name
            HAVING COUNT(*) >= 2
            ORDER BY total_spent DESC
            """,
            (user_id, start_date, end_date),
        )
        return cursor.fetchall()
