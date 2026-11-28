"""
J.L. FinCore - one-time copy of the existing records from the old local MySQL
database (Prism) into Turso (beyond the CBSE syllabus; the application never runs this).

    venv\\Scripts\\python.exe migrate_mysql_to_turso.py

* MySQL is only READ. Nothing there is changed or deleted.
* Ids are copied as they are, so every transaction, conversation, message and
  memory stays linked to the same user.
* Safe to run again: a row whose id is already in Turso is skipped, never overwritten.
* Needs TURSO_DATABASE_URL and TURSO_AUTH_TOKEN, plus MYSQL_PASSWORD for the old
  database, in .env, and the mysql-connector-python package that the earlier
  version of the app installed. The app itself no longer needs MySQL.
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from core import database                              # noqa: E402  (needs the .env values first)
from webapp import chatbot_store, customization        # noqa: E402

# Parents before children, so every FOREIGN KEY finds its row.
TABLES = [("users", "user_id"), ("transactions", "transaction_id"), ("user_preferences", "user_id"),
          ("chatbot_settings", "user_id"), ("chatbot_conversations", "conversation_id"),
          ("chatbot_messages", "message_id"), ("chatbot_memories", "memory_id")]
# MySQL saved times in this computer's local time; Turso keeps them in UTC.
LOCAL_TIME = timezone(timedelta(minutes=int(os.environ.get("TIMEZONE_OFFSET_MINUTES", "330"))))


def for_turso(value):
    if isinstance(value, (bytearray, memoryview)):              # images
        return bytes(value)
    if isinstance(value, timedelta):                            # MySQL TIME
        return (datetime.min + value).time()
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=LOCAL_TIME)
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def main():
    if not os.environ.get("TURSO_DATABASE_URL") or not os.environ.get("TURSO_AUTH_TOKEN"):
        print("TURSO_DATABASE_URL and TURSO_AUTH_TOKEN must be set in .env before copying.")
        return 1
    try:
        import mysql.connector
    except ImportError:
        print("The mysql-connector-python package is needed only for this copy: pip install mysql-connector-python")
        return 1
    try:
        source = mysql.connector.connect(host="localhost", user="root", database="Prism",
                                         password=os.environ.get("MYSQL_PASSWORD", ""))
    except mysql.connector.Error as error:
        print("Could not reach the local MySQL database, so no records were copied:", error.msg)
        return 1

    database.create_tables()
    customization.create_preferences_table()
    chatbot_store.create_tables()
    problems = 0
    reader = source.cursor()
    for table, key in TABLES:
        reader.execute(f"SHOW TABLES LIKE '{table}'")
        if not reader.fetchall():
            print(f"{table:24} not in MySQL, nothing to copy")
            continue
        with database.get_cursor() as cursor:
            cursor.execute(f"PRAGMA table_info({table})")
            turso_columns = [row["name"] for row in cursor.fetchall()]
            cursor.execute(f"SELECT {key} FROM {table}")
            already = {row[key] for row in cursor.fetchall()}
        reader.execute(f"SHOW COLUMNS FROM {table}")
        columns = [row[0] for row in reader.fetchall() if row[0] in turso_columns]
        reader.execute(f"SELECT {', '.join(columns)} FROM {table} ORDER BY {key}")
        rows = reader.fetchall()

        position = columns.index(key)
        insert = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(['?'] * len(columns))})"
        copied = skipped = failed = 0
        for row in rows:
            if row[position] in already:
                skipped += 1
                continue
            try:
                with database.get_cursor() as cursor:
                    cursor.execute(insert, tuple(for_turso(value) for value in row))
                copied += 1
            except database.DatabaseError as error:    # report the row and carry on with the rest
                failed += 1
                print(f"   could not copy {table} {key}={row[position]}: {error}")
        problems += failed
        print(f"{table:24} {len(rows):5} in MySQL   {copied:5} copied   {skipped:5} already in Turso   {failed:3} failed")

    reader.close()
    source.close()
    print("\nFinished. MySQL was only read; nothing there was changed.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
