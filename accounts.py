"""Account persistence shared by application signup and local tooling."""

import hashlib
import os

from psycopg import Connection
from psycopg.rows import DictRow


def register_user(conn: Connection[DictRow], email: str, password: str) -> int | None:
    """Register a new account, returning None if the email is already registered."""
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()
    row = conn.execute(
        """
        INSERT INTO users (email, password_hash) VALUES (%s, %s)
        ON CONFLICT (email) DO NOTHING
        RETURNING id
        """,
        (email, f"{salt}${digest}"),
    ).fetchone()
    return row["id"] if row is not None else None
