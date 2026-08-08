"""SQLite database management with schema, transactions, and helper functions."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, Generator, List, Optional, Tuple

from config import DB_PATH, DEFAULT_ADMIN, BCRYPT_ROUNDS
from passlib.hash import bcrypt

logger = logging.getLogger(__name__)


def _connect(path: str = DB_PATH) -> sqlite3.Connection:
    """
    Create a new SQLite connection with pragmas set for safety and concurrency.
    """
    conn = sqlite3.connect(path, detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


@contextmanager
def get_conn(path: str = DB_PATH) -> Generator[sqlite3.Connection, None, None]:
    """
    Context manager yielding a DB connection and ensuring it is closed.
    """
    conn = _connect(path)
    try:
        yield conn
    finally:
        conn.close()


def initialize(path: str = DB_PATH) -> None:
    """
    Initialize database schema and create necessary tables and indexes.
    Ensures an admin user exists (with default password; change after init).
    """
    logger.info("Initializing database: %s", path)
    with get_conn(path) as conn:
        cur = conn.cursor()
        # Users: store normalized_username for case-insensitive uniqueness
        cur.executescript(
            """
BEGIN;
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    normalized_username TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    email TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_admin INTEGER NOT NULL DEFAULT 0,
    UNIQUE(normalized_username)
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS reset_tokens (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMP NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS journal_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP,
    title TEXT,
    content TEXT,
    mood TEXT,
    tags TEXT,
    is_shared INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_journal_user_created ON journal_entries(user_id, created_at);

CREATE TABLE IF NOT EXISTS deleted_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    original_entry_id INTEGER,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    deleted_at TIMESTAMP NOT NULL,
    reason TEXT
);

CREATE TABLE IF NOT EXISTS reactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL REFERENCES journal_entries(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reaction TEXT NOT NULL,
    reacted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(entry_id, user_id) -- prevent reaction spam (one per user/entry)
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    metadata TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS login_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    normalized_username TEXT,
    attempted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    success INTEGER NOT NULL DEFAULT 0,
    ip TEXT
);

COMMIT;
"""
        )
        conn.commit()

        # Ensure admin user exists
        cur.execute("SELECT id FROM users WHERE normalized_username = ?", (DEFAULT_ADMIN["username"].strip().lower(),))
        row = cur.fetchone()
        if not row:
            logger.info("Creating default admin user")
            pw_hash = bcrypt.using(rounds=BCRYPT_ROUNDS).hash(DEFAULT_ADMIN["password"])
            cur.execute(
                "INSERT INTO users (username, normalized_username, password_hash, is_admin) VALUES (?, ?, ?, ?)",
                (DEFAULT_ADMIN["username"], DEFAULT_ADMIN["username"].strip().lower(), pw_hash, 1),
            )
            conn.commit()


def execute(
    query: str, params: Optional[Tuple[Any, ...]] = None, path: str = DB_PATH
) -> sqlite3.Cursor:
    """
    Execute a single query in its own connection and return the cursor.
    Use for simple reads/writes when a transaction scope isn't required.
    """
    with get_conn(path) as conn:
        cur = conn.cursor()
        cur.execute(query, params or ())
        conn.commit()
        return cur


def fetchone(query: str, params: Optional[Tuple[Any, ...]] = None, path: str = DB_PATH) -> Optional[sqlite3.Row]:
    """Fetch one row."""
    with get_conn(path) as conn:
        cur = conn.cursor()
        cur.execute(query, params or ())
        return cur.fetchone()


def fetchall(query: str, params: Optional[Tuple[Any, ...]] = None, path: str = DB_PATH) -> List[sqlite3.Row]:
    """Fetch all rows."""
    with get_conn(path) as conn:
        cur = conn.cursor()
        cur.execute(query, params or ())
        return cur.fetchall()


def create_user(username: str, password_hash: str, email: Optional[str] = None) -> int:
    """
    Create a user and return user id. Username must be normalized prior to call.
    Raises sqlite3.IntegrityError on duplicate normalized_username.
    """
    normalized = username.strip().lower()
    logger.debug("Creating user %s (normalized=%s)", username, normalized)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO users (username, normalized_username, password_hash, email) VALUES (?, ?, ?, ?)",
            (username.strip(), normalized, password_hash, email),
        )
        conn.commit()
        user_id = cur.lastrowid
        logger.info("Created user id=%d", user_id)
        return int(user_id)


def get_user_by_normalized(normalized_username: str) -> Optional[sqlite3.Row]:
    """
    Retrieve a user row by normalized_username.
    """
    return fetchone("SELECT * FROM users WHERE normalized_username = ?", (normalized_username,))


def record_login_attempt(normalized_username: str, success: bool, ip: Optional[str] = None) -> None:
    """
    Record a login attempt for rate limiting and audit.
    """
    execute(
        "INSERT INTO login_attempts (normalized_username, success, ip) VALUES (?, ?, ?)",
        (normalized_username, 1 if success else 0, ip),
    )


def count_recent_failed_attempts(normalized_username: str, window_seconds: int) -> int:
    """
    Count failed attempts within the past window_seconds.
    """
    cutoff = datetime.utcnow().timestamp() - window_seconds
    rows = fetchone(
        "SELECT COUNT(*) as cnt FROM login_attempts WHERE normalized_username = ? AND success = 0 AND strftime('%s', attempted_at) > ?",
        (normalized_username, str(int(cutoff))),
    )
    return int(rows["cnt"]) if rows else 0


def create_session(token: str, user_id: int, expires_at: datetime) -> None:
    """Create session token."""
    execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)", (token, user_id, expires_at))


def get_session(token: str) -> Optional[sqlite3.Row]:
    """Fetch session by token and check expiry."""
    row = fetchone("SELECT * FROM sessions WHERE token = ?", (token,))
    return row


def delete_session(token: str) -> None:
    execute("DELETE FROM sessions WHERE token = ?", (token,))


def create_reset_token(token: str, user_id: int, expires_at: datetime) -> None:
    execute("INSERT INTO reset_tokens (token, user_id, expires_at) VALUES (?, ?, ?)", (token, user_id, expires_at))


def consume_reset_token(token: str) -> Optional[int]:
    """
    Mark reset token as used and return user_id if valid.
    """
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT user_id, used, expires_at FROM reset_tokens WHERE token = ?", (token,))
        row = cur.fetchone()
        if not row:
            return None
        if row["used"]:
            return None
        # Check expiry
        expires_at = row["expires_at"]
        if isinstance(expires_at, str):
            expires_at_ts = datetime.fromisoformat(expires_at)
        else:
            expires_at_ts = expires_at
        if expires_at_ts < datetime.utcnow():
            return None
        # mark used
        cur.execute("UPDATE reset_tokens SET used = 1 WHERE token = ?", (token,))
        conn.commit()
        return int(row["user_id"])


def add_audit_log(user_id: Optional[int], action: str, metadata: Optional[str] = None) -> None:
    execute("INSERT INTO audit_logs (user_id, action, metadata) VALUES (?, ?, ?)", (user_id, action, metadata))
