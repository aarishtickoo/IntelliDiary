from __future__ import annotations

import logging
from contextlib import nullcontext
from datetime import date
from types import EllipsisType
from typing import Any

import numpy as np
from psycopg import Connection
from psycopg.rows import DictRow

from backend.ai.extractor import DiaryExtractor
from backend.ai.generation_service import GenerationService
from backend.schema import Entry, EntryType, Message
from backend.ai.semantic_search import EMBEDDING_MODEL_NAME, get_semantic_search
from backend.store import EMBEDDING_DIMENSIONS, DiaryStore

logger = logging.getLogger(__name__)


class EntryEmbeddingError(RuntimeError):
    """Embedding generation or persistence failed."""


def _embed_text(text: str) -> np.ndarray:
    try:
        embedding = get_semantic_search().embed(text)
        if embedding.shape != (EMBEDDING_DIMENSIONS,) or not np.isclose(np.linalg.norm(embedding), 1.0):
            raise ValueError("Unexpected embedding dimensions or norm")
        return embedding
    except Exception as exc:
        logger.error("Entry embedding generation failed (%s)", type(exc).__name__)
        raise EntryEmbeddingError("Could not generate the entry embedding.") from None


def create_entry_for_user(
    store: DiaryStore, user_id: int, entry: Entry, *, connection: Connection[DictRow] | None = None
) -> Entry:
    embedding = _embed_text(entry.content)
    with (nullcontext(connection) if connection is not None else store._connect()) as conn:
        entry_id = store.create_entry(user_id, entry, connection=conn)
        if not store.upsert_entry_embedding(user_id, entry_id, embedding, EMBEDDING_MODEL_NAME, connection=conn):
            raise EntryEmbeddingError("Could not store the entry embedding.")
        saved_entry = store.get_entry(user_id, entry_id, connection=conn)
        if saved_entry is None:
            raise EntryEmbeddingError("Could not retrieve the saved entry.")
        return saved_entry


def edit_entry_for_user(
    store: DiaryStore,
    user_id: int,
    entry_id: str,
    *,
    title: str | None = None,
    content: str | None = None,
    entry_type: EntryType | None = None,
    entry_date: date | None | EllipsisType = ...,
) -> Entry | None:
    with store._connect() as conn:
        # Serialize content comparison and vector replacement with other edits.
        entry = store.get_entry(user_id, entry_id, connection=conn, for_update=True)
        if entry is None:
            return None

        embedding = None
        if content is not None and content != entry.content:
            embedding = _embed_text(content)

        store.edit_entry(
            user_id, entry_id, title=title, content=content, entry_type=entry_type,
            entry_date=entry_date, connection=conn,
        )
        if embedding is not None and not store.upsert_entry_embedding(
            user_id, entry_id, embedding, EMBEDDING_MODEL_NAME, connection=conn,
        ):
            raise EntryEmbeddingError("Could not store the entry embedding.")
        return store.get_entry(user_id, entry_id, connection=conn)


def search_entries_for_user(
    store: DiaryStore, user_id: int, query: str, top_k: int = 5
) -> list[tuple[Entry, float]]:
    embedding = _embed_text(query)
    return store.search_similar_entries(user_id, embedding, EMBEDDING_MODEL_NAME, limit=top_k)


def send_message_for_user(
    store: DiaryStore, user_id: int, question: str, conversation_id: str | None = None
) -> tuple[str, str] | None:
    """Generate and persist a diary answer, returning the conversation ID and answer."""
    history: list[Message] = []
    if conversation_id is not None:
        if store.get_conversation(user_id, conversation_id) is None:
            return None
        history = store.list_messages(user_id, conversation_id)[-10:]

    previous_questions = [message.content for message in history if message.role == "user"][-2:]
    query = "\n".join([*previous_questions, question])
    matches = search_entries_for_user(store, user_id, query)
    answer = GenerationService().generate(question, matches, history=history)

    with store._connect() as conn:
        if conversation_id is None:
            conversation_id = store.create_conversation(user_id, question[:60], connection=conn)

        # Keep the conversation and both messages in a single transaction.
        if store.add_message(user_id, conversation_id, "user", question, connection=conn) is None:
            conn.rollback()
            return None
        if store.add_message(user_id, conversation_id, "assistant", answer, connection=conn) is None:
            conn.rollback()
            return None

    return conversation_id, answer


def extract_entry_for_user(
    store: DiaryStore,
    extractor: DiaryExtractor,
    user_id: int,
    entry_id: str,
    text: str,
    entry_date: str | None = None,
) -> dict[str, Any]:
    existing_items = store.list_items(user_id=user_id)
    existing_names = [i["canonical_name"] for i in existing_items if i.get("canonical_name")]

    result = extractor.extract(
        entry_id=entry_id,
        text=text,
        entry_date=entry_date,
        existing_candidates=existing_names or None,
    )
    persistence = store.save_extraction_result(user_id=user_id, result=result)
    return {
        "extracted": result.model_dump(mode="json"),
        "persistence": persistence,
    }
