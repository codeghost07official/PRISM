"""
J.L. FinCore web layer - saved chatbot data (beyond the CBSE syllabus).

Settings, conversations, messages and long-term memories. Every function takes
the signed-in user's id and every query is limited to it, so one user can never
reach another user's chatbot data.
"""

from core.database import get_cursor

CREATE_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS chatbot_settings (
        user_id             INT PRIMARY KEY,
        bot_name            VARCHAR(30),
        user_address        VARCHAR(30),
        avatar_choice       VARCHAR(20),
        avatar              BLOB,
        avatar_version      BIGINT,
        preset              VARCHAR(20),
        custom_instructions VARCHAR(1500),
        speech_enabled      BOOLEAN NOT NULL DEFAULT TRUE,
        voice               VARCHAR(20),
        speech_rate         DECIMAL(3,2) NOT NULL DEFAULT 1.00,
        memory_enabled      BOOLEAN NOT NULL DEFAULT TRUE,
        context_summary     TEXT,
        memory_changes      INT NOT NULL DEFAULT 0,
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chatbot_conversations (
        conversation_id    INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id            INT          NOT NULL,
        title              VARCHAR(80)  NOT NULL,
        summary            TEXT,
        summarized_through BIGINT       NOT NULL DEFAULT 0,
        created_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_chatbot_conversations_user ON chatbot_conversations (user_id, updated_at)",
    """
    CREATE TABLE IF NOT EXISTS chatbot_messages (
        message_id      INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id BIGINT      NOT NULL,
        user_id         INT         NOT NULL,
        role            VARCHAR(9)  NOT NULL CHECK (role IN ('user', 'assistant')),
        content         TEXT        NOT NULL,
        created_at      DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (conversation_id) REFERENCES chatbot_conversations(conversation_id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_chatbot_messages_conversation ON chatbot_messages (conversation_id, message_id)",
    """
    CREATE TABLE IF NOT EXISTS chatbot_memories (
        memory_id  INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id    INT          NOT NULL,
        category   VARCHAR(20)  NOT NULL CHECK (category IN
                   ('financial_goal', 'spending_habit', 'preference', 'budget_constraint', 'planned_purchase', 'context')),
        content    VARCHAR(300) NOT NULL,
        source     VARCHAR(12)  NOT NULL CHECK (source IN ('stated', 'transactions', 'tentative')),
        importance SMALLINT     NOT NULL DEFAULT 2 CHECK (importance BETWEEN 1 AND 3),
        created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_chatbot_memories_user ON chatbot_memories (user_id, category)",
]

DEFAULT_SETTINGS = {
    "bot_name": "Finny", "user_address": "", "avatar_choice": "orbit", "avatar_version": None,
    "preset": "friendly", "custom_instructions": "", "speech_enabled": True, "voice": "Kore",
    "speech_rate": 1.0, "memory_enabled": True, "context_summary": "", "memory_changes": 0,
    "ai_provider": "gemini", "ollama_model": "llama3.2:latest",
}
# The only columns save_settings() may change. Names never come from the user.
SETTING_COLUMNS = ("bot_name", "user_address", "avatar_choice", "preset", "custom_instructions", "speech_enabled",
                   "voice", "speech_rate", "memory_enabled", "context_summary", "memory_changes",
                   "ai_provider", "ollama_model")
MAX_MEMORIES = 200


# Columns added after the first version. They are added only if missing, so no data is touched.
ADDED_SETTINGS_COLUMNS = {
    "ai_provider": "VARCHAR(10) NOT NULL DEFAULT 'gemini'",
    "ollama_model": "VARCHAR(40) NOT NULL DEFAULT 'llama3.2:latest'",
}


def create_tables():
    with get_cursor() as cursor:
        for statement in CREATE_TABLES:
            cursor.execute(statement)
        cursor.execute("PRAGMA table_info(chatbot_settings)")
        present = {row["name"] for row in cursor.fetchall()}
        for column, definition in ADDED_SETTINGS_COLUMNS.items():
            if column not in present:
                cursor.execute(f"ALTER TABLE chatbot_settings ADD COLUMN {column} {definition}")


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def get_settings(user_id):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT bot_name, user_address, avatar_choice, avatar_version, preset, custom_instructions,
                   speech_enabled, voice, speech_rate, memory_enabled, context_summary, memory_changes,
                   ai_provider, ollama_model
            FROM chatbot_settings WHERE user_id = ?
            """,
            (user_id,),
        )
        row = cursor.fetchone()
    settings = dict(DEFAULT_SETTINGS)
    if row:
        for key, value in row.items():
            if value is not None:
                settings[key] = value
    settings["speech_rate"] = float(settings["speech_rate"])
    for key in ("speech_enabled", "memory_enabled"):        # the database stores BOOLEAN as 0 or 1
        settings[key] = bool(settings[key])
    return settings


def save_settings(user_id, **changes):
    columns = [column for column in changes if column in SETTING_COLUMNS]
    if len(columns) != len(changes):
        raise ValueError("Unknown chatbot setting.")
    names = ", ".join(columns)
    holders = ", ".join(["?"] * len(columns))
    updates = ", ".join(f"{column} = excluded.{column}" for column in columns)
    with get_cursor() as cursor:
        cursor.execute(
            f"INSERT INTO chatbot_settings (user_id, {names}) VALUES (?, {holders}) "
            f"ON CONFLICT(user_id) DO UPDATE SET {updates}",
            [user_id] + [changes[column] for column in columns],
        )


def save_avatar(user_id, image, version):
    with get_cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO chatbot_settings (user_id, avatar, avatar_version) VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET avatar = excluded.avatar, avatar_version = excluded.avatar_version
            """,
            (user_id, image, version),
        )


def remove_avatar(user_id):
    with get_cursor() as cursor:
        cursor.execute("UPDATE chatbot_settings SET avatar = NULL, avatar_version = NULL WHERE user_id = ?", (user_id,))


def read_avatar(user_id):
    with get_cursor() as cursor:
        cursor.execute("SELECT avatar FROM chatbot_settings WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
    return bytes(row["avatar"]) if row and row["avatar"] is not None else None


# ---------------------------------------------------------------------------
# Conversations and messages
# ---------------------------------------------------------------------------

def list_conversations(user_id, limit=100):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT c.conversation_id, c.title, c.updated_at,
                   (SELECT substr(m.content, 1, 160) FROM chatbot_messages m
                    WHERE m.conversation_id = c.conversation_id AND m.user_id = c.user_id
                    ORDER BY m.message_id DESC LIMIT 1) AS preview
            FROM chatbot_conversations c
            WHERE c.user_id = ? ORDER BY c.updated_at DESC, c.conversation_id DESC LIMIT ?
            """,
            (user_id, limit),
        )
        return cursor.fetchall()


def create_conversation(user_id, title):
    with get_cursor() as cursor:
        cursor.execute(
            "INSERT INTO chatbot_conversations (user_id, title) VALUES (?, ?)",
            (user_id, title[:80]),
        )
        return cursor.lastrowid


def get_conversation(user_id, conversation_id):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT conversation_id, title, summary, summarized_through FROM chatbot_conversations
            WHERE conversation_id = ? AND user_id = ?
            """,
            (conversation_id, user_id),
        )
        return cursor.fetchone()


def rename_conversation(user_id, conversation_id, title):
    with get_cursor() as cursor:
        cursor.execute("UPDATE chatbot_conversations SET title = ? WHERE conversation_id = ? AND user_id = ?",
                       (title[:80], conversation_id, user_id))
        return cursor.rowcount == 1


def delete_conversation(user_id, conversation_id):
    with get_cursor() as cursor:
        cursor.execute("DELETE FROM chatbot_messages WHERE conversation_id = ? AND user_id = ?", (conversation_id, user_id))
        cursor.execute("DELETE FROM chatbot_conversations WHERE conversation_id = ? AND user_id = ?",
                       (conversation_id, user_id))
        return cursor.rowcount == 1


def clear_conversations(user_id):
    with get_cursor() as cursor:
        cursor.execute("DELETE FROM chatbot_messages WHERE user_id = ?", (user_id,))
        cursor.execute("DELETE FROM chatbot_conversations WHERE user_id = ?", (user_id,))
        return cursor.rowcount


def save_conversation_summary(user_id, conversation_id, summary, through_message):
    with get_cursor() as cursor:
        cursor.execute(
            "UPDATE chatbot_conversations SET summary = ?, summarized_through = ? WHERE conversation_id = ? AND user_id = ?",
            (summary, through_message, conversation_id, user_id),
        )


def add_exchange(user_id, conversation_id, user_text, assistant_text):
    """Save a question and its reply together. Returns both saved messages."""
    insert = "INSERT INTO chatbot_messages (conversation_id, user_id, role, content) VALUES (?, ?, ?, ?)"
    with get_cursor() as cursor:            # one transaction: both messages are saved, or neither
        cursor.execute(insert, (conversation_id, user_id, "user", user_text))
        question_id = cursor.lastrowid
        cursor.execute(insert, (conversation_id, user_id, "assistant", assistant_text))
        reply_id = cursor.lastrowid
        cursor.execute("UPDATE chatbot_conversations SET updated_at = CURRENT_TIMESTAMP WHERE conversation_id = ? AND user_id = ?",
                       (conversation_id, user_id))
        cursor.execute(
            "SELECT message_id, role, content, created_at FROM chatbot_messages WHERE message_id IN (?, ?) ORDER BY message_id",
            (question_id, reply_id),
        )
        return cursor.fetchall()


def list_messages(user_id, conversation_id, before_id=None, limit=30):
    """The newest messages, oldest first. before_id loads the page before it."""
    condition = "AND message_id < ?" if before_id else ""
    params = [conversation_id, user_id] + ([before_id] if before_id else []) + [limit]
    with get_cursor() as cursor:
        cursor.execute(
            f"""
            SELECT message_id, role, content, created_at FROM chatbot_messages
            WHERE conversation_id = ? AND user_id = ? {condition}
            ORDER BY message_id DESC LIMIT ?
            """,
            params,
        )
        return list(reversed(cursor.fetchall()))


def messages_after(user_id, conversation_id, after_id):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT message_id, role, content FROM chatbot_messages
            WHERE conversation_id = ? AND user_id = ? AND message_id > ? ORDER BY message_id
            """,
            (conversation_id, user_id, after_id),
        )
        return cursor.fetchall()


def get_assistant_message(user_id, message_id):
    with get_cursor() as cursor:
        cursor.execute("SELECT content FROM chatbot_messages WHERE message_id = ? AND user_id = ? AND role = 'assistant'",
                       (message_id, user_id))
        row = cursor.fetchone()
    return row["content"] if row else None


# ---------------------------------------------------------------------------
# Long-term memory
# ---------------------------------------------------------------------------

def list_memories(user_id):
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT memory_id, category, content, source, importance, updated_at FROM chatbot_memories
            WHERE user_id = ? ORDER BY category, importance DESC, updated_at DESC
            """,
            (user_id,),
        )
        return cursor.fetchall()


def add_memory(user_id, category, content, source, importance):
    with get_cursor() as cursor:
        cursor.execute(
            "INSERT INTO chatbot_memories (user_id, category, content, source, importance) VALUES (?, ?, ?, ?, ?)",
            (user_id, category, content[:300], source, importance),
        )
        # Keep the store bounded: the least important, oldest memories go first.
        cursor.execute("SELECT memory_id FROM chatbot_memories WHERE user_id = ? ORDER BY importance DESC, updated_at DESC",
                       (user_id,))
        extra = [row["memory_id"] for row in cursor.fetchall()][MAX_MEMORIES:]
        for memory_id in extra:
            cursor.execute("DELETE FROM chatbot_memories WHERE memory_id = ? AND user_id = ?", (memory_id, user_id))


def update_memory(user_id, memory_id, content, source=None):
    with get_cursor() as cursor:
        cursor.execute(
            """
            UPDATE chatbot_memories SET content = ?, source = COALESCE(?, source), updated_at = CURRENT_TIMESTAMP
            WHERE memory_id = ? AND user_id = ?
            """,
            (content[:300], source, memory_id, user_id),
        )
        return cursor.rowcount == 1


def delete_memory(user_id, memory_id):
    with get_cursor() as cursor:
        cursor.execute("DELETE FROM chatbot_memories WHERE memory_id = ? AND user_id = ?", (memory_id, user_id))
        return cursor.rowcount == 1


def delete_transaction_memories(user_id):
    with get_cursor() as cursor:
        cursor.execute("DELETE FROM chatbot_memories WHERE user_id = ? AND source = 'transactions'", (user_id,))


def clear_memories(user_id):
    with get_cursor() as cursor:
        cursor.execute("DELETE FROM chatbot_memories WHERE user_id = ?", (user_id,))
        return cursor.rowcount
