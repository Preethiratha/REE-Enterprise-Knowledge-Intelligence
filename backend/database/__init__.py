"""SQLite persistence and additive schema initialization for REE."""

import sqlite3

from backend.core.config import settings

DATABASE_PATH = settings.DATABASE_PATH


def get_connection():
    connection = sqlite3.connect(DATABASE_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = get_connection()
    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS workspace_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT NOT NULL,
                email TEXT NOT NULL DEFAULT '',
                department TEXT NOT NULL DEFAULT '',
                job_title TEXT NOT NULL DEFAULT 'Administrator'
            )
            """
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO workspace_profile
                (id, name, email, department, job_title)
            VALUES (1, 'Preethi', '', '', 'Administrator')
            """
        )

        # Authentication schema is additive. The legacy workspace_profile row
        # is intentionally retained as-is and is never used to infer a role.
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL CHECK(length(full_name) BETWEEN 2 AND 50),
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user', 'administrator')),
                account_status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(account_status IN ('pending', 'active', 'suspended')),
                terms_version TEXT NOT NULL,
                privacy_version TEXT NOT NULL,
                policy_accepted_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_login TEXT
            );

            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                department TEXT NOT NULL DEFAULT '',
                job_title TEXT NOT NULL DEFAULT 'User',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS auth_sessions (
                id TEXT PRIMARY KEY,
                token_hash TEXT NOT NULL UNIQUE,
                csrf_hash TEXT NOT NULL,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                revoked_at TEXT,
                ip_hash TEXT NOT NULL DEFAULT '',
                user_agent TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_auth_sessions_user
                ON auth_sessions(user_id, revoked_at, expires_at);

            CREATE TABLE IF NOT EXISTS login_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email_hash TEXT NOT NULL,
                ip_hash TEXT NOT NULL,
                attempted_at TEXT NOT NULL,
                succeeded INTEGER NOT NULL DEFAULT 0 CHECK(succeeded IN (0, 1))
            );
            CREATE INDEX IF NOT EXISTS idx_login_attempts_email_time
                ON login_attempts(email_hash, attempted_at);
            CREATE INDEX IF NOT EXISTS idx_login_attempts_ip_time
                ON login_attempts(ip_hash, attempted_at);

            CREATE TABLE IF NOT EXISTS password_reset_tokens (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_password_reset_user
                ON password_reset_tokens(user_id, used_at, expires_at);

            CREATE TABLE IF NOT EXISTS auth_audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                event_type TEXT NOT NULL,
                created_at TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_auth_audit_user_time
                ON auth_audit_events(user_id, created_at);
            """
        )
        connection.execute("PRAGMA user_version = 1")
        connection.commit()
    finally:
        connection.close()


def read_workspace_profile():
    initialize_database()
    connection = get_connection()
    try:
        row = connection.execute(
            "SELECT name, email, department, job_title "
            "FROM workspace_profile WHERE id = 1"
        ).fetchone()
    finally:
        connection.close()
    return dict(row)


def save_workspace_profile(profile):
    initialize_database()
    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE workspace_profile
            SET name = ?, email = ?, department = ?, job_title = ?
            WHERE id = 1
            """,
            (
                profile["name"],
                profile["email"],
                profile["department"],
                profile["job_title"],
            ),
        )
        connection.commit()
    finally:
        connection.close()
    return read_workspace_profile()


def check_database_readiness():
    """Check the existing workspace database without creating or mutating it."""
    if not DATABASE_PATH.is_file():
        return {"ready": False, "detail": "SQLite file is missing."}

    connection = None
    try:
        connection = sqlite3.connect(DATABASE_PATH, timeout=1)
        integrity = connection.execute("PRAGMA quick_check").fetchone()[0]
        if integrity != "ok":
            return {"ready": False, "detail": "SQLite quick_check failed."}

        connection.execute("SELECT name FROM workspace_profile WHERE id = 1").fetchone()
        required_tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if not {"users", "user_profiles", "auth_sessions", "password_reset_tokens"}.issubset(required_tables):
            return {"ready": False, "detail": "Authentication schema migration is incomplete."}
        return {"ready": True, "detail": "SQLite integrity check passed."}
    except sqlite3.Error:
        return {"ready": False, "detail": "SQLite is unavailable or invalid."}
    finally:
        if connection is not None:
            connection.close()
