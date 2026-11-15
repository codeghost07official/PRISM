"""
J.L. FinCore - one-time copy of existing records from the old Neon (PostgreSQL)
database into local MySQL (beyond the CBSE syllabus; the application never runs this).

    venv\\Scripts\\python.exe migrate_from_neon.py

* Neon is only READ, in a read-only session. Nothing there is changed or deleted.
* Ids are copied as they are, so every transaction, conversation, message and
  memory stays linked to the same user.
* Safe to run again: a row whose id is already in MySQL is skipped, never overwritten.
* Needs DATABASE_URL (the old Neon connection string) in .env, and the psycopg2
  package that the earlier version of the app installed. The app itself needs neither.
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
LOCAL_TIME = timezone(timedelta(minutes=int(os.environ.get("TIMEZONE_OFFSET_MINUTES", "330"))))


def for_mysql(value):
    if isinstance(value, memoryview):                   # images
        return bytes(value)
    if isinstance(value, datetime) and value.tzinfo:    # times saved with a time zone
        return value.astimezone(LOCAL_TIME).replace(tzinfo=None)
    return value


def main():
    address = os.environ.get("DATABASE_URL", "").strip()
    if not address:
        print("DATABASE_URL (the old Neon connection string) is not in .env, so there is nothing to copy.")
        return 1
    try:
        import psycopg2
    except ImportError:
        print("The psycopg2 package is needed only for this copy. Install it with: pip install psycopg2-binary")
        return 1
    try:
        source = psycopg2.connect(address, connect_timeout=15)
    except psycopg2.Error as error:
        print("Could not reach Neon, so no records were copied:", str(error).strip().splitlines()[0])
        return 1
    source.set_session(readonly=True)

    database.create_tables()
    customization.create_preferences_table()
    chatbot_store.create_tables()
    target = database.connect()
    cursor = target.cursor()
    problems = 0
    for table, key in TABLES:
        with source.cursor() as reader:
            reader.execute("SELECT column_name FROM information_schema.columns "
                           "WHERE table_schema = 'public' AND table_name = %s", (table,))
            neon_columns = {row[0] for row in reader.fetchall()}
            if not neon_columns:
                print(f"{table:24} not in Neon, nothing to copy")
                continue
            cursor.execute(f"SHOW COLUMNS FROM {table}")
            columns = [row[0] for row in cursor.fetchall() if row[0] in neon_columns]
            reader.execute(f"SELECT {', '.join(columns)} FROM {table} ORDER BY {key}")
            rows = reader.fetchall()

        cursor.execute(f"SELECT {key} FROM {table}")
        already = {row[0] for row in cursor.fetchall()}
        position = columns.index(key)
        insert = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})"
        copied = skipped = failed = 0
        for row in rows:
            if row[position] in already:
                skipped += 1
                continue
            try:
                cursor.execute(insert, tuple(for_mysql(value) for value in row))
                copied += 1
            except Exception as error:   # report the row and carry on with the rest
                failed += 1
                print(f"   could not copy {table} {key}={row[position]}: {error}")
        problems += failed
        print(f"{table:24} {len(rows):5} in Neon   {copied:5} copied   {skipped:5} already in MySQL   {failed:3} failed")

    cursor.close()
    target.close()
    source.close()
    print("\nFinished. Neon was only read; nothing there was changed.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
