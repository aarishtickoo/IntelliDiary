"""Generate and verify one-time codes for account actions."""

import hmac
import os
import secrets


def generate_otp() -> str:
    """Generate a random six-digit code, preserving leading zeroes."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(user_id: int, otp: str, purpose: str = "email_verification") -> str:
    """Hash a user's code for a specific account action."""
    if purpose not in ("email_verification", "password_reset"):
        raise ValueError("Unsupported OTP purpose.")
    secret_key = os.getenv("OTP_SECRET_KEY")
    if not secret_key:
        raise RuntimeError("Set OTP_SECRET_KEY to hash verification codes.")

    message = f"{purpose}:{user_id}:{otp}".encode("utf-8")
    return hmac.digest(secret_key.encode("utf-8"), message, "sha256").hex()


def verify_otp(
    user_id: int, otp: str, otp_hash: str, purpose: str = "email_verification"
) -> bool:
    """Check a user's code against the hash for the requested purpose."""
    return hmac.compare_digest(hash_otp(user_id, otp, purpose), otp_hash)
