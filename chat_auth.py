"""
SQLite-backed authentication for ICS Chat System.

Provides register() and authenticate() used by the server during login/signup.
Passwords are stored as SHA-256(salt + password) with a per-user random salt.
Database file: chat_users.db (created automatically on first run).
"""

import sqlite3
import hashlib
import os

DB_FILE = "chat_users.db"


def _get_conn():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            username    TEXT PRIMARY KEY,
            salt        TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    return conn


def _hash_password(salt, password):
    return hashlib.sha256((salt + password).encode()).hexdigest()


def register(username, password):
    """
    Register a new user.
    Returns (True, "registered") on success.
    Returns (False, "username taken") if the username already exists.
    Returns (False, error_message) on DB error.
    """
    conn = _get_conn()
    try:
        salt = os.urandom(16).hex()
        pw_hash = _hash_password(salt, password)
        conn.execute(
            "INSERT INTO users (username, salt, password_hash) VALUES (?, ?, ?)",
            (username, salt, pw_hash),
        )
        conn.commit()
        return True, "registered"
    except sqlite3.IntegrityError:
        return False, "username taken"
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()


def authenticate(username, password):
    """
    Verify login credentials.
    Returns (True, "ok") if credentials match.
    Returns (False, "no-user") if username does not exist.
    Returns (False, "wrong-password") if password is incorrect.
    """
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT salt, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if row is None:
            return False, "no-user"
        salt, stored_hash = row
        if _hash_password(salt, password) == stored_hash:
            return True, "ok"
        return False, "wrong-password"
    finally:
        conn.close()


def user_exists(username):
    """Return True if the username is in the DB."""
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT 1 FROM users WHERE username = ?", (username,)
        ).fetchone()
        return row is not None
    finally:
        conn.close()
