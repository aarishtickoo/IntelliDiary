"""Account persistence shared by application signup and local tooling."""

import hashlib
import os

from psycopg import Connection
from psycopg.rows import DictRow


def hash_password(password: str) -> str:
    """Hash a password in the format used by password sign-in."""
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()
    return f"{salt}${digest}"


def register_user(conn: Connection[DictRow], email: str, password: str) -> int | None:
    """Register a new account, returning None if the email is already registered."""
    row = conn.execute(
        """
        INSERT INTO users (email, password_hash) VALUES (%s, %s)
        ON CONFLICT (email) DO NOTHING
        RETURNING id
        """,
        (email, hash_password(password)),
    ).fetchone()
    return row["id"] if row is not None else None


def get_or_create_google_user(
    conn: Connection[DictRow], subject: str, email: str, *, allow_create: bool = True
) -> tuple[int, str] | None:
    """Resolve a Google subject or create an account when permitted."""
    conn.execute(
        """
        UPDATE users SET email_verified = TRUE
        WHERE google_subject = %s AND email = %s AND NOT email_verified
        """,
        (subject, email),
    )
    lookup = "SELECT id, email FROM users WHERE google_subject = %s AND email_verified"
    row = conn.execute(lookup, (subject,)).fetchone()
    if row is not None:
        return row["id"], row["email"]

    if not allow_create:
        return None

    row = conn.execute(
        """
        INSERT INTO users (email, google_subject, email_verified) VALUES (%s, %s, TRUE)
        ON CONFLICT DO NOTHING
        RETURNING id, email
        """,
        (email, subject),
    ).fetchone()
    if row is None:
        # A concurrent callback may have created this Google account first.
        row = conn.execute(lookup, (subject,)).fetchone()
    return (row["id"], row["email"]) if row is not None else None
