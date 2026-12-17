"""Send transactional emails through Amazon SES."""

import os

import boto3
from botocore.exceptions import BotoCoreError, ClientError


def send_email(to: str, subject: str, body: str) -> None:
    """Send a plain-text email through Amazon SES."""
    region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION")
    sender = os.environ["SES_FROM_EMAIL"]
    if not region or not sender:
        raise RuntimeError("Set AWS_REGION or AWS_DEFAULT_REGION, and SES_FROM_EMAIL.")

    try:
        ses = boto3.client("ses", region_name=region)
        ses.send_email(
            Source=sender,
            Destination={"ToAddresses": [to]},
            Message={
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {"Text": {"Data": body, "Charset": "UTF-8"}},
            },
        )
    except (BotoCoreError, ClientError) as exc:
        raise RuntimeError("Could not send email through Amazon SES.") from exc


def send_verification_email(to: str, otp: str) -> None:
    """Send an IntelliDiary verification code."""
    send_email(
        to,
        "Your IntelliDiary verification code",
        f"Your IntelliDiary verification code is {otp}.",
    )


def send_password_reset_email(to: str, otp: str) -> None:
    """Send an IntelliDiary password reset code."""
    send_email(
        to,
        "Your IntelliDiary password reset code",
        f"Your IntelliDiary password reset code is {otp}.",
    )
