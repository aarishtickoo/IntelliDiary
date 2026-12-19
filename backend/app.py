from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import time
from datetime import date
from pathlib import Path
from typing import Any

from authlib.integrations.starlette_client import OAuth, OAuthError
from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from groq import APIError
from httpx import HTTPError
from itsdangerous import BadData, URLSafeTimedSerializer
from joserfc.errors import JoseError
from psycopg import Connection, Error as DatabaseError
from psycopg.rows import DictRow
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.sessions import SessionMiddleware

from backend.accounts import get_or_create_google_user, register_user
from backend.ai.extractor import DiaryExtractor
from backend.email_service import send_password_reset_email, send_verification_email
from backend.otp_service import generate_otp, hash_otp
from backend.schema import Category, Entry, EntryType, Conversation, Message, SendMessageRequest, SendMessageResponse, Feedback, FeedbackRequest
from backend.service import (
    EntryEmbeddingError,
    create_entry_for_user,
    edit_entry_for_user,
    extract_entry_for_user,
    search_entries_for_user,
    send_message_for_user,
)
from backend.store import DiaryStore

load_dotenv()
INVITE_ONLY = os.getenv("INVITE_ONLY", "true").lower() == "true"
INVITED_EMAILS = {
    email.strip().lower()
    for email in os.getenv("INVITED_EMAILS", "").split(",")
    if email.strip()
}
INVITE_ONLY_MESSAGE = "IntelliDiary is currently invite-only. Please use an invited email address."

AUTH_SECRET = os.getenv("INTELLIDIARY_AUTH_SECRET")
if not AUTH_SECRET or len(AUTH_SECRET) < 32:
    raise RuntimeError("Set INTELLIDIARY_AUTH_SECRET to a strong private value.")

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")
GOOGLE_REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", "")
GOOGLE_COOKIE_SECURE = GOOGLE_REDIRECT_URI.startswith("https://")
GOOGLE_HANDOFF_PATH = "/api/auth/google/complete"
GOOGLE_HANDOFF_COOKIE = "intellidiary_google_handoff"
GOOGLE_HANDOFF_TTL = 60
google_handoff = URLSafeTimedSerializer(AUTH_SECRET, salt="google-sign-in-handoff")
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
logger = logging.getLogger(__name__)

app = FastAPI(title="IntelliDiary")
oauth = OAuth()
if GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET and GOOGLE_REDIRECT_URI:
    app.add_middleware(
        SessionMiddleware,
        secret_key=AUTH_SECRET,
        session_cookie="intellidiary_oauth",
        max_age=600,
        same_site="lax",
        https_only=GOOGLE_COOKIE_SECURE,
    )
    oauth.register(
        name="google",
        client_id=GOOGLE_CLIENT_ID,
        client_secret=GOOGLE_CLIENT_SECRET,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
    )

store = DiaryStore()
extractor = DiaryExtractor()
bearer_auth = HTTPBearer(auto_error=False)


def _verify_password(password: str, stored_hash: str) -> bool:
    """Check a password against its stored salted hash."""
    try:
        salt, digest = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()
    return hmac.compare_digest(candidate, digest)


def _create_token(user_id: int, email: str, session_version: int) -> str:
    """Sign a token issued after email verification."""
    payload = {
        "uid": user_id,
        "email": email,
        "email_verified": True,
        "session_version": session_version,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    encoded = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8")
    sig = hmac.new(
        AUTH_SECRET.encode("utf-8"), encoded.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return f"{encoded}.{sig}"


def _decode_token(token: str) -> dict[str, Any]:
    """Validate the signature and expiry of an IntelliDiary bearer token."""
    try:
        encoded, sig = token.split(".", 1)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid token format") from exc
    expected_sig = hmac.new(
        AUTH_SECRET.encode("utf-8"), encoded.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=401, detail="Invalid token signature")
    payload = json.loads(base64.urlsafe_b64decode(encoded.encode("utf-8")).decode("utf-8"))
    if payload.get("exp", 0) < int(time.time()):
        raise HTTPException(status_code=401, detail="Token expired")
    return payload


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_auth),
) -> dict[str, Any]:
    """Resolve a bearer token for an account with a verified email."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    user = _decode_token(credentials.credentials.strip())
    if user.get("email_verified") is not True:
        raise HTTPException(status_code=401, detail="Sign in again to continue")
    _require_verified_session(user["uid"], user["email"], user.get("session_version", 0))
    return user


def _require_verified_session(user_id: int, email: str, session_version: int) -> None:
    """Require a verified account and its current session version."""
    with store._connect() as conn:
        row = conn.execute(
            "SELECT email_verified, session_version FROM users WHERE id = %s AND email = %s",
            (user_id, email),
        ).fetchone()
    if row is None or not row["email_verified"]:
        raise HTTPException(status_code=403, detail="Email verification required")
    if row["session_version"] != session_version:
        raise HTTPException(status_code=401, detail="Session expired. Sign in again.")


class AuthRequest(BaseModel):
    """Email and password credentials for account authentication."""

    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=6)


class VerifyEmailRequest(AuthRequest):
    """Credentials and the six-digit code sent to the account email."""

    otp: str = Field(pattern=r"^[0-9]{6}$", min_length=6, max_length=6)


class ForgotPasswordRequest(BaseModel):
    """Account email for a password reset request."""

    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\x00]+$")


class VerifyResetCodeRequest(ForgotPasswordRequest):
    """Account email and the six-digit password reset code."""

    otp: str = Field(pattern=r"^[0-9]{6}$", min_length=6, max_length=6)


class ResetPasswordRequest(ForgotPasswordRequest):
    """Account email, reset token, and replacement password."""

    reset_token: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=1024)


class ExtractEntryRequest(BaseModel):
    """Diary entry text and metadata for liked-item extraction."""

    entry_id: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    entry_date: str | None = None


class CreateEntryRequest(BaseModel):
    """Fields for creating a diary entry."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, pattern=r"\S")
    content: str = ""
    entry_type: EntryType = "one_time"
    entry_date: date | None = None


class EditEntryRequest(BaseModel):
    """Optional updates to an existing diary entry."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, pattern=r"\S")
    content: str | None = None
    entry_type: EntryType | None = None
    entry_date: date | None = None

    @field_validator("title", "content", "entry_type")
    @classmethod
    def reject_null_fields(cls, value: str | None) -> str:
        """Reject explicit null values for required entry fields."""
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class ConversationTitleRequest(BaseModel):
    """Title for creating or renaming a conversation."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, pattern=r"\S")


def _registration_allowed(email: str) -> bool:
    """Check whether a normalized email can create a new account."""
    return not INVITE_ONLY or email in INVITED_EMAILS


@app.post("/api/auth/signup", tags=["Authentication"])
def signup(req: AuthRequest) -> dict[str, Any]:
    """Register a password account and send its first verification code."""
    email = req.email.strip().lower()
    if not _registration_allowed(email):
        raise HTTPException(status_code=403, detail=INVITE_ONLY_MESSAGE)
    with store._connect() as conn:
        user_id = register_user(conn, email, req.password)
        if user_id is None:
            raise HTTPException(status_code=409, detail="Email already registered")
        _send_email_otp(conn, user_id, email)
    return {"verification_required": True, "user_id": user_id, "email": email}


def _password_account(req: AuthRequest) -> DictRow:
    """Resolve an account after validating its password."""
    email = req.email.strip().lower()
    with store._connect() as conn:
        row = conn.execute(
            """
            SELECT id, email, password_hash, email_verified, session_version
            FROM users WHERE email = %s
            """,
            (email,),
        ).fetchone()
    if not row or not row["password_hash"] or not _verify_password(req.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return row


def _send_email_otp(conn: Connection[DictRow], user_id: int, email: str) -> None:
    """Save and send a code, rolling back the caller's transaction on failure."""
    otp = generate_otp()
    try:
        otp_hash = hash_otp(user_id, otp)
        result = store.save_email_verification(conn, user_id, otp_hash)
        if result == "cooldown":
            raise HTTPException(status_code=429, detail="Wait 60 seconds between verification emails")
        if result == "unavailable":
            raise HTTPException(status_code=409, detail="Email verification is unavailable for this account")
        send_verification_email(email, otp)
    except RuntimeError as exc:
        logger.error("Unable to prepare or send a verification email")
        raise HTTPException(status_code=503, detail="Could not send verification email. Try again.") from exc


@app.post("/api/auth/verify-email", tags=["Authentication"])
def verify_email(req: VerifyEmailRequest) -> dict[str, Any]:
    """Verify an email code and issue a token after the transaction commits."""
    row = _password_account(req)
    try:
        result = store.verify_email_otp(row["id"], req.otp)
    except RuntimeError as exc:
        logger.error("Unable to check an email verification code")
        raise HTTPException(status_code=503, detail="Email verification is temporarily unavailable") from exc

    if result == "locked":
        raise HTTPException(status_code=429, detail="Too many incorrect attempts. Request a new code.")
    if result == "expired":
        raise HTTPException(status_code=400, detail="Verification code is missing or expired. Request a new code.")
    if result == "invalid":
        raise HTTPException(status_code=400, detail="Incorrect verification code")
    if result == "unavailable":
        raise HTTPException(status_code=409, detail="Email verification is unavailable for this account")
    return {
        "token": _create_token(row["id"], row["email"], row["session_version"]),
        "user_id": row["id"],
        "email": row["email"],
    }


@app.post("/api/auth/resend-verification", tags=["Authentication"])
def resend_verification(req: AuthRequest) -> dict[str, bool]:
    """Send a replacement verification code after the resend cooldown."""
    row = _password_account(req)
    with store._connect() as conn:
        _send_email_otp(conn, row["id"], row["email"])
    return {"verification_required": True}


@app.post("/api/auth/login", tags=["Authentication"])
def login(req: AuthRequest) -> dict[str, Any]:
    """Issue a token for a verified password account."""
    row = _password_account(req)
    if not row["email_verified"]:
        raise HTTPException(status_code=403, detail="Email verification required")
    return {
        "token": _create_token(row["id"], row["email"], row["session_version"]),
        "user_id": row["id"],
        "email": row["email"],
    }


def _password_reset_user_id(conn: Connection[DictRow], email: str) -> int | None:
    """Find the verified password account eligible for a reset."""
    row = conn.execute(
        """
        SELECT id FROM users
        WHERE email = %s AND email_verified AND password_hash IS NOT NULL
        """,
        (email,),
    ).fetchone()
    return row["id"] if row is not None else None


def _allow_password_reset_request(action: str, email: str, request: Request) -> bool:
    """Apply reset limits using the client address provided by the ASGI server."""
    ip = request.client.host if request.client is not None else "unknown"
    return store.allow_password_reset_request(action, email, ip)


def _send_password_reset_otp(email: str) -> None:
    """Save and send a reset code in the background, rolling back on delivery failure."""
    try:
        with store._connect() as conn:
            user_id = _password_reset_user_id(conn, email)
            if user_id is None:
                return
            otp = generate_otp()
            otp_hash = hash_otp(user_id, otp, purpose="password_reset")
            if store.save_password_reset(conn, user_id, otp_hash) == "saved":
                send_password_reset_email(email, otp)
    except (DatabaseError, KeyError, RuntimeError):
        logger.error("Unable to prepare or send a password reset email")


@app.post("/api/auth/forgot-password", status_code=202, tags=["Authentication"])
def forgot_password(
    req: ForgotPasswordRequest, request: Request, background_tasks: BackgroundTasks
) -> dict[str, str]:
    """Accept a reset request without revealing account eligibility or delivery status."""
    email = req.email.strip().lower()
    if _allow_password_reset_request("forgot-password", email, request):
        background_tasks.add_task(_send_password_reset_otp, email)
    return {"message": "If the account is eligible, a password reset code will be sent."}


@app.post("/api/auth/verify-reset-code", tags=["Authentication"])
def verify_reset_code(
    req: VerifyResetCodeRequest, request: Request, response: Response
) -> dict[str, str]:
    """Exchange a valid password reset code for a single-use reset token."""
    email = req.email.strip().lower()
    if not _allow_password_reset_request("verify-reset-code", email, request):
        raise HTTPException(status_code=429, detail="Too many password reset requests. Try again later.")

    with store._connect() as conn:
        user_id = _password_reset_user_id(conn, email)
    if user_id is not None:
        try:
            _, token = store.issue_password_reset_token(user_id, req.otp)
        except RuntimeError as exc:
            logger.error("Unable to check a password reset code")
            raise HTTPException(status_code=503, detail="Password reset is temporarily unavailable") from exc
        if token is not None:
            response.headers["Cache-Control"] = "no-store"
            return {"reset_token": token}
    raise HTTPException(status_code=400, detail="Invalid or expired password reset code.")


@app.post("/api/auth/reset-password", status_code=204, tags=["Authentication"])
def reset_password(req: ResetPasswordRequest, request: Request) -> Response:
    """Set a new password and invalidate existing sessions using a valid reset token."""
    email = req.email.strip().lower()
    if not _allow_password_reset_request("reset-password", email, request):
        raise HTTPException(status_code=429, detail="Too many password reset requests. Try again later.")

    with store._connect() as conn:
        user_id = _password_reset_user_id(conn, email)
    if user_id is None or not store.update_password_with_reset_token(
        user_id, req.reset_token, req.new_password
    ):
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token.")
    return Response(status_code=204)


@app.get("/api/auth/google/login", response_class=RedirectResponse, status_code=302, tags=["Authentication"])
async def google_login(request: Request) -> RedirectResponse:
    """Start the Google OpenID Connect authorization flow."""
    google = oauth.create_client("google")
    if google is None or not GOOGLE_REDIRECT_URI:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")

    response = await google.authorize_redirect(request, GOOGLE_REDIRECT_URI)
    response.headers["Cache-Control"] = "no-store"
    return response


def _resolve_google_user(subject: str, email: str, allow_create: bool) -> tuple[int, str, int] | None:
    """Resolve the Google account and bind the handoff to its session version."""
    with store._connect() as conn:
        account = get_or_create_google_user(conn, subject, email, allow_create=allow_create)
        if account is None:
            return None
        user_id, account_email = account
        row = conn.execute(
            "SELECT session_version FROM users WHERE id = %s", (user_id,)
        ).fetchone()
        return (user_id, account_email, row["session_version"]) if row is not None else None


def _google_auth_redirect(result: str) -> RedirectResponse:
    """Return to the sign-in page with a status marker."""
    return RedirectResponse(
        f"/frontend/html/authentication.html?google={result}",
        status_code=303,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@app.get("/api/auth/google/callback", response_class=RedirectResponse, status_code=303, tags=["Authentication"])
async def google_callback(request: Request) -> RedirectResponse:
    """Verify the Google identity and resolve its IntelliDiary account."""
    google = oauth.create_client("google")
    if google is None:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")

    try:
        token = await google.authorize_access_token(
            request,
            claims_options={
                "iss": {"essential": True, "value": "https://accounts.google.com"},
                "aud": {"essential": True, "value": google.client_id},
            },
        )
    except (OAuthError, JoseError):
        return _google_auth_redirect("failed")
    except HTTPError:
        return _google_auth_redirect("unavailable")

    # Authlib populates userinfo only after validating the ID token with the saved nonce.
    userinfo = token.get("userinfo")
    subject = userinfo.get("sub") if userinfo else None
    if not token.get("id_token") or not isinstance(subject, str) or not subject:
        return _google_auth_redirect("failed")

    email = userinfo.get("email")
    if userinfo.get("email_verified") is not True or not isinstance(email, str) or not email.strip():
        return _google_auth_redirect("unverified_email")

    email = email.strip().lower()
    allow_create = _registration_allowed(email)
    account = await run_in_threadpool(_resolve_google_user, subject, email, allow_create)
    if account is None:
        return _google_auth_redirect("email_in_use" if allow_create else "invite_only")

    response = _google_auth_redirect("complete")
    response.set_cookie(
        GOOGLE_HANDOFF_COOKIE,
        google_handoff.dumps(account),
        max_age=GOOGLE_HANDOFF_TTL,
        path=GOOGLE_HANDOFF_PATH,
        secure=GOOGLE_COOKIE_SECURE,
        httponly=True,
        samesite="strict",
    )
    return response


@app.post(GOOGLE_HANDOFF_PATH, tags=["Authentication"])
def complete_google_login(request: Request, response: Response) -> dict[str, Any]:
    """Issue the IntelliDiary bearer token for a verified Google sign-in."""
    handoff = request.cookies.get(GOOGLE_HANDOFF_COOKIE)
    if not handoff or oauth.create_client("google") is None:
        raise HTTPException(status_code=401, detail="Google sign-in expired. Start again.")
    try:
        user_id, email, *versions = google_handoff.loads(handoff, max_age=GOOGLE_HANDOFF_TTL)
        session_version = versions[0] if versions else 0
    except (BadData, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Google sign-in expired. Start again.") from exc

    _require_verified_session(user_id, email, session_version)
    response.delete_cookie(
        GOOGLE_HANDOFF_COOKIE,
        path=GOOGLE_HANDOFF_PATH,
        secure=GOOGLE_COOKIE_SECURE,
        httponly=True,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return {"token": _create_token(user_id, email, session_version), "user_id": user_id, "email": email}


@app.post("/api/entries/extract", tags=["Entries"])
def extract_and_save(
    req: ExtractEntryRequest, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    """Extract and save liked items from the user's diary entry."""
    return extract_entry_for_user(
        store=store,
        extractor=extractor,
        user_id=int(user["uid"]),
        entry_id=req.entry_id,
        text=req.text,
        entry_date=req.entry_date,
    )


def _get_entry_or_404(user_id: int, entry_id: str) -> Entry:
    """Retrieve an owned entry or raise a 404."""
    entry = store.get_entry(user_id, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    return entry


@app.post("/api/entries", status_code=201, tags=["Entries"])
def create_entry(req: CreateEntryRequest, user: dict[str, Any] = Depends(get_current_user)) -> Entry:
    """Create a diary entry and its search embedding."""
    try:
        return create_entry_for_user(store, int(user["uid"]), Entry(**req.model_dump()))
    except (EntryEmbeddingError, DatabaseError) as exc:
        logger.error("Entry creation failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not save entry. Please try again.") from None


@app.get("/api/entries", tags=["Entries"])
def list_entries(
    entry_type: EntryType | None = Query(default=None),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[Entry]:
    """List the user's diary entries, optionally filtered by entry type."""
    return store.list_entries(int(user["uid"]), entry_type=entry_type)


class EntrySearchResult(BaseModel):
    """A matching diary entry and its similarity score."""

    entry: Entry
    similarity: float


@app.get("/api/entries/search", tags=["Entries"])
def search_entries(
    q: str = Query(min_length=1),
    top_k: int = Query(default=5, ge=1, le=50),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[EntrySearchResult]:
    """Search the user's diary entries by semantic similarity."""
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Search query cannot be blank.")

    try:
        matches = search_entries_for_user(store, int(user["uid"]), query, top_k)
    except (EntryEmbeddingError, DatabaseError) as exc:
        logger.error("Entry search failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not search entries. Please try again.") from None
    return [EntrySearchResult(entry=entry, similarity=score) for entry, score in matches]


@app.get("/api/entries/{entry_id}", tags=["Entries"])
def get_entry(entry_id: str, user: dict[str, Any] = Depends(get_current_user)) -> Entry:
    """Retrieve a diary entry owned by the authenticated user."""
    return _get_entry_or_404(int(user["uid"]), entry_id)


@app.patch("/api/entries/{entry_id}", tags=["Entries"])
def edit_entry(
    entry_id: str, req: EditEntryRequest, user: dict[str, Any] = Depends(get_current_user)
) -> Entry:
    """Update an owned diary entry and refresh its embedding as needed."""
    try:
        entry = edit_entry_for_user(store, int(user["uid"]), entry_id, **req.model_dump(exclude_unset=True))
    except (EntryEmbeddingError, DatabaseError) as exc:
        logger.error("Entry edit failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not save entry. Please try again.") from None
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    return entry


@app.delete("/api/entries/{entry_id}", status_code=204, tags=["Entries"])
def delete_entry(entry_id: str, user: dict[str, Any] = Depends(get_current_user)) -> Response:
    """Delete an owned diary entry."""
    if not store.delete_entry(int(user["uid"]), entry_id):
        raise HTTPException(status_code=404, detail="Entry not found")
    return Response(status_code=204)


def _get_conversation_or_404(user_id: int, conversation_id: str) -> Conversation:
    """Retrieve an owned conversation or raise a 404."""
    conversation = store.get_conversation(user_id, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@app.post("/api/conversations", status_code=201, tags=["Conversations"])
def create_conversation(
    req: ConversationTitleRequest, user: dict[str, Any] = Depends(get_current_user)
) -> Conversation:
    """Create a conversation for the authenticated user."""
    user_id = int(user["uid"])
    try:
        conversation_id = store.create_conversation(user_id, req.title)
        return _get_conversation_or_404(user_id, conversation_id)
    except DatabaseError as exc:
        logger.error("Conversation creation failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not save conversation. Please try again.") from None


@app.get("/api/conversations", tags=["Conversations"])
def list_conversations(user: dict[str, Any] = Depends(get_current_user)) -> list[Conversation]:
    """List the authenticated user's conversations."""
    return store.list_conversations(int(user["uid"]))


@app.post("/api/conversations/messages", tags=["Conversations"])
def send_message(
    req: SendMessageRequest, user: dict[str, Any] = Depends(get_current_user)
) -> SendMessageResponse:
    """Generate and save an answer to the user's diary question."""
    try:
        result = send_message_for_user(store, int(user["uid"]), req.question.strip(), req.conversation_id)
    except (EntryEmbeddingError, DatabaseError) as exc:
        logger.error("Conversation message failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not process message. Please try again.") from None
    except APIError as exc:
        logger.error("Conversation answer generation failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Could not generate an answer. Please try again.") from None

    if result is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conversation_id, answer = result
    return SendMessageResponse(conversation_id=conversation_id, answer=answer)


@app.get("/api/conversations/{conversation_id}", tags=["Conversations"])
def get_conversation(conversation_id: str, user: dict[str, Any] = Depends(get_current_user)) -> Conversation:
    """Retrieve an owned conversation."""
    return _get_conversation_or_404(int(user["uid"]), conversation_id)


@app.patch("/api/conversations/{conversation_id}", tags=["Conversations"])
def rename_conversation(
    conversation_id: str, req: ConversationTitleRequest, user: dict[str, Any] = Depends(get_current_user)
) -> Conversation:
    """Rename an owned conversation."""
    user_id = int(user["uid"])
    try:
        if not store.rename_conversation(user_id, conversation_id, req.title):
            raise HTTPException(status_code=404, detail="Conversation not found")
        return _get_conversation_or_404(user_id, conversation_id)
    except DatabaseError as exc:
        logger.error("Conversation rename failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not save conversation. Please try again.") from None


@app.delete("/api/conversations/{conversation_id}", status_code=204, tags=["Conversations"])
def delete_conversation(conversation_id: str, user: dict[str, Any] = Depends(get_current_user)) -> Response:
    """Delete an owned conversation and its messages."""
    if not store.delete_conversation(int(user["uid"]), conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return Response(status_code=204)


@app.get("/api/conversations/{conversation_id}/messages", tags=["Conversations"])
def list_messages(conversation_id: str, user: dict[str, Any] = Depends(get_current_user)) -> list[Message]:
    """Retrieve the messages in an owned conversation."""
    user_id = int(user["uid"])
    _get_conversation_or_404(user_id, conversation_id)
    return store.list_messages(user_id, conversation_id)


@app.post("/api/audio/transcribe", tags=["Audio"])
def transcribe_audio(
    audio: UploadFile = File(...),
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, str]:
    """Transcribe an uploaded audio recording of up to 10 MiB."""
    max_bytes = 10 * 1024 * 1024
    clip = audio.file.read(max_bytes + 1)

    if not clip:
        raise HTTPException(status_code=400, detail="The recording is empty.")
    if len(clip) > max_bytes:
        raise HTTPException(status_code=413, detail="The recording exceeds 10 MiB.")

    model = os.getenv("GROQ_TRANSCRIPTION_MODEL")
    if not model:
        raise HTTPException(status_code=503, detail="GROQ_TRANSCRIPTION_MODEL is not configured.")

    try:
        result = extractor.client.audio.transcriptions.create(
            file=(audio.filename or "recording.webm", clip),
            model=model,
            response_format="json",
        )
    except APIError as exc:
        raise HTTPException(status_code=502, detail="Could not transcribe the recording.") from exc

    text = result.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="No speech was transcribed.")
    return {"text": text}


@app.get("/api/items", tags=["Items"])
def get_items(
    category: Category | None = Query(default=None),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """List the user's liked items, optionally filtered by category."""
    return store.list_items(user_id=int(user["uid"]), category=category)


@app.post("/api/feedback", status_code=201, tags=["Feedback"])
def submit_feedback(req: FeedbackRequest, user: dict[str, Any] = Depends(get_current_user)) -> Feedback:
    """Save feedback submitted by the authenticated user."""
    try:
        return store.create_feedback(int(user["uid"]), req.content.strip())
    except DatabaseError as exc:
        logger.error("Feedback submission failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not send feedback. Please try again.") from None


@app.get("/", response_class=FileResponse, tags=["Frontend"])
@app.get("/frontend/html/authentication.html", response_class=FileResponse, include_in_schema=False, tags=["Frontend"])
def authentication_page() -> FileResponse:
    """Serve the IntelliDiary sign-in page."""
    return FileResponse(
        FRONTEND_DIR / "html" / "authentication.html",
        media_type="text/html",
        headers={"Cache-Control": "no-store"},
    )


app.mount("/frontend", StaticFiles(directory=FRONTEND_DIR), name="frontend")
