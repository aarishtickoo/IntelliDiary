"""Generate and verify one-time codes for email verification."""

import hmac
import os
import secrets


def generate_otp() -> str:
    """Generate a random six-digit code, preserving leading zeroes."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(user_id: int, otp: str) -> str:
    """Hash a user's code with HMAC-SHA256 using OTP_SECRET_KEY."""
    secret_key = os.getenv("OTP_SECRET_KEY")
    if not secret_key:
        raise RuntimeError("Set OTP_SECRET_KEY to hash verification codes.")

    message = f"{user_id}:{otp}".encode("utf-8")
    return hmac.digest(secret_key.encode("utf-8"), message, "sha256").hex()


def verify_otp(user_id: int, otp: str, otp_hash: str) -> bool:
    """Check whether a user's code matches its stored hash."""
    return hmac.compare_digest(hash_otp(user_id, otp), otp_hash)
