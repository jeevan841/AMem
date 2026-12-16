"""Small local account store for the Streamlit app.

Accounts live in a SQLite file next to the app (users.db, gitignored).
Passwords are hashed with scrypt from the standard library, so there is
nothing extra to install.
"""

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.getenv("AMEM_USERS_DB") or Path(__file__).with_name("users.db"))

MIN_PASSWORD = 8
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    """Raised with a message that is safe to show to the person."""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            salt BLOB NOT NULL,
            pw_hash BLOB NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    return conn


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
        maxmem=64 * 1024 * 1024,
    )


def _normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def sign_up(name: str, email: str, password: str, confirm: str) -> dict:
    name = (name or "").strip()
    email = _normalize_email(email)

    if not name:
        raise AuthError("Enter your name.")
    if not EMAIL_RE.match(email):
        raise AuthError("Enter a valid email address.")
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(f"Use a password with at least {MIN_PASSWORD} characters.")
    if password != confirm:
        raise AuthError("The two passwords don't match.")

    salt = secrets.token_bytes(16)
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        with closing(_connect()) as conn, conn:
            conn.execute(
                "INSERT INTO users (email, name, salt, pw_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                (email, name, salt, _hash(password, salt), created),
            )
    except sqlite3.IntegrityError:
        raise AuthError("An account with this email already exists. Log in instead.")
    except sqlite3.Error as exc:
        raise AuthError(f"Could not create the account: {exc}")
    return {"name": name, "email": email}


def log_in(email: str, password: str) -> dict:
    email = _normalize_email(email)
    try:
        with closing(_connect()) as conn:
            row = conn.execute(
                "SELECT name, salt, pw_hash FROM users WHERE email = ?", (email,)
            ).fetchone()
    except sqlite3.Error as exc:
        raise AuthError(f"Could not reach the account database: {exc}")

    # Hash even when the email is unknown so both cases take about as long.
    if row is None:
        _hash(password or "", b"\x00" * 16)
        raise AuthError("Email or password is incorrect.")

    name, salt, stored = row
    if not hmac.compare_digest(_hash(password or "", salt), stored):
        raise AuthError("Email or password is incorrect.")
    return {"name": name, "email": email}
