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

from fastapi import Depends, FastAPI, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from groq import APIError
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field, field_validator

from accounts import register_user
from extractor import DiaryExtractor
from generation_service import GenerationService
from schema import Category, Entry, EntryType
from service import (
    EntryEmbeddingError,
    create_entry_for_user,
    edit_entry_for_user,
    extract_entry_for_user,
    search_entries_for_user,
)
from store import DiaryStore

AUTH_SECRET = os.getenv("INTELLIDIARY_AUTH_SECRET", "dev-secret-change-in-prod")
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7
FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"
logger = logging.getLogger(__name__)

app = FastAPI(title="IntelliDiary")
store = DiaryStore()
extractor = DiaryExtractor()
bearer_auth = HTTPBearer(auto_error=False)


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, digest = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()
    return hmac.compare_digest(candidate, digest)


def _create_token(user_id: int, email: str) -> str:
    payload = {"uid": user_id, "email": email, "exp": int(time.time()) + TOKEN_TTL_SECONDS}
    encoded = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8")
    sig = hmac.new(
        AUTH_SECRET.encode("utf-8"), encoded.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return f"{encoded}.{sig}"


def _decode_token(token: str) -> dict[str, Any]:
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
    if credentials is None:
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    return _decode_token(credentials.credentials.strip())


class AuthRequest(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=6)


class ExtractEntryRequest(BaseModel):
    entry_id: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    entry_date: str | None = None


class CreateEntryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, pattern=r"\S")
    content: str = ""
    entry_type: EntryType = "one_time"
    entry_date: date | None = None


class EditEntryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, pattern=r"\S")
    content: str | None = None
    entry_type: EntryType | None = None
    entry_date: date | None = None

    @field_validator("title", "content", "entry_type")
    @classmethod
    def reject_null_fields(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class RagRecallRequest(BaseModel):
    """A natural-language question about the authenticated user's diary."""

    question: str = Field(min_length=1, pattern=r"\S")


@app.post("/api/auth/signup")
def signup(req: AuthRequest) -> dict[str, Any]:
    email = req.email.strip().lower()
    with store._connect() as conn:
        user_id = register_user(conn, email, req.password)
        if user_id is None:
            raise HTTPException(status_code=409, detail="Email already registered")
    return {"token": _create_token(user_id, email), "user_id": user_id, "email": email}


@app.post("/api/auth/login")
def login(req: AuthRequest) -> dict[str, Any]:
    email = req.email.strip().lower()
    with store._connect() as conn:
        row = conn.execute(
            "SELECT id, email, password_hash FROM users WHERE email = %s", (email,)
        ).fetchone()
    if not row or not _verify_password(req.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {
        "token": _create_token(row["id"], row["email"]),
        "user_id": row["id"],
        "email": row["email"],
    }


@app.post("/api/entries/extract")
def extract_and_save(
    req: ExtractEntryRequest, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    return extract_entry_for_user(
        store=store,
        extractor=extractor,
        user_id=int(user["uid"]),
        entry_id=req.entry_id,
        text=req.text,
        entry_date=req.entry_date,
    )


def _get_entry_or_404(user_id: int, entry_id: str) -> Entry:
    entry = store.get_entry(user_id, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    return entry


@app.post("/api/entries", status_code=201)
def create_entry(req: CreateEntryRequest, user: dict[str, Any] = Depends(get_current_user)) -> Entry:
    try:
        return create_entry_for_user(store, int(user["uid"]), Entry(**req.model_dump()))
    except (EntryEmbeddingError, DatabaseError) as exc:
        logger.error("Entry creation failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not save entry. Please try again.") from None


@app.get("/api/entries")
def list_entries(
    entry_type: EntryType | None = Query(default=None),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[Entry]:
    return store.list_entries(int(user["uid"]), entry_type=entry_type)


class EntrySearchResult(BaseModel):
    entry: Entry
    similarity: float


@app.get("/api/entries/search")
def search_entries(
    q: str = Query(min_length=1),
    top_k: int = Query(default=5, ge=1, le=50),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[EntrySearchResult]:
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Search query cannot be blank.")

    try:
        matches = search_entries_for_user(store, int(user["uid"]), query, top_k)
    except (EntryEmbeddingError, DatabaseError) as exc:
        logger.error("Entry search failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not search entries. Please try again.") from None
    return [EntrySearchResult(entry=entry, similarity=score) for entry, score in matches]


@app.get("/api/entries/{entry_id}")
def get_entry(entry_id: str, user: dict[str, Any] = Depends(get_current_user)) -> Entry:
    return _get_entry_or_404(int(user["uid"]), entry_id)


@app.patch("/api/entries/{entry_id}")
def edit_entry(
    entry_id: str, req: EditEntryRequest, user: dict[str, Any] = Depends(get_current_user)
) -> Entry:
    try:
        entry = edit_entry_for_user(store, int(user["uid"]), entry_id, **req.model_dump(exclude_unset=True))
    except (EntryEmbeddingError, DatabaseError) as exc:
        logger.error("Entry edit failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not save entry. Please try again.") from None
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    return entry


@app.delete("/api/entries/{entry_id}", status_code=204)
def delete_entry(entry_id: str, user: dict[str, Any] = Depends(get_current_user)) -> Response:
    if not store.delete_entry(int(user["uid"]), entry_id):
        raise HTTPException(status_code=404, detail="Entry not found")
    return Response(status_code=204)


@app.post("/api/audio/transcribe")
def transcribe_audio(
    audio: UploadFile = File(...),
    _user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, str]:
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


@app.get("/api/items")
def get_items(
    category: Category | None = Query(default=None),
    user: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return store.list_items(user_id=int(user["uid"]), category=category)


@app.post("/api/recall/rag")
def ask_rag_recall(
    req: RagRecallRequest, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, str]:
    """Answer a question using the authenticated user's relevant diary entries."""
    question = req.question.strip()
    try:
        matches = search_entries_for_user(store, int(user["uid"]), question)
    except (EntryEmbeddingError, DatabaseError) as exc:
        logger.error("RAG entry search failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not search entries. Please try again.") from None

    try:
        answer = GenerationService().generate(question, matches)
    except APIError as exc:
        logger.error("RAG answer generation failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Could not generate an answer. Please try again.") from None
    return {"answer": answer}


@app.get("/", response_class=FileResponse)
@app.get("/frontend/html/authentication.html", response_class=FileResponse, include_in_schema=False)
def authentication_page() -> FileResponse:
    return FileResponse(
        FRONTEND_DIR / "html" / "authentication.html",
        media_type="text/html",
        headers={"Cache-Control": "no-store"},
    )


app.mount("/frontend", StaticFiles(directory=FRONTEND_DIR), name="frontend")
