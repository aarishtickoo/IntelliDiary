"""Run with python -m backend.smokeScripts.smoke_entry_embeddings against a development database."""

from unittest.mock import patch
from uuid import uuid4

import numpy as np
from pgvector import Vector
from pgvector.psycopg import register_vector

from backend.schema import Entry
from backend.ai.semantic_search import EMBEDDING_MODEL_NAME
from backend.service import EntryEmbeddingError, create_entry_for_user, edit_entry_for_user
from backend.store import EMBEDDING_DIMENSIONS, DiaryStore


def read_embedding(store: DiaryStore, entry_id: str) -> dict | None:
    """Return a stored embedding as a float32 NumPy array for numerical checks."""
    with store._connect() as conn:
        register_vector(conn)
        row = conn.execute(
            "SELECT embedding, model_name, updated_at FROM entry_embeddings WHERE entry_id = %s",
            (entry_id,),
        ).fetchone()

    if row is None:
        return None

    embedding = row["embedding"]
    if isinstance(embedding, Vector):
        embedding = embedding.to_numpy()
    return row | {"embedding": np.asarray(embedding, dtype=np.float32)}


def main() -> None:
    store = DiaryStore()
    with store._connect() as conn:
        row = conn.execute(
            "INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING id",
            (f"embedding-smoke-{uuid4()}@example.invalid", "smoke-test-no-login"),
        ).fetchone()
        user_id = row["id"]

    try:
        entry = create_entry_for_user(
            store, user_id, Entry(title="Smoke test", content="I practised classical piano.", entry_type="recurring"),
        )
        assert entry.id is not None
        original = read_embedding(store, entry.id)
        assert original is not None
        assert original["model_name"] == EMBEDDING_MODEL_NAME
        assert original["embedding"].shape == (EMBEDDING_DIMENSIONS,)
        assert np.isclose(np.linalg.norm(original["embedding"]), 1.0)

        changed = edit_entry_for_user(store, user_id, entry.id, content="I went kayaking along the coast.")
        assert changed is not None and changed.content != entry.content
        updated = read_embedding(store, entry.id)
        assert updated is not None
        assert updated["updated_at"] > original["updated_at"]
        assert not np.allclose(updated["embedding"], original["embedding"])

        edit_entry_for_user(store, user_id, entry.id, title="Renamed smoke test")
        unchanged = read_embedding(store, entry.id)
        assert unchanged is not None
        assert unchanged["updated_at"] == updated["updated_at"]
        assert np.array_equal(unchanged["embedding"], updated["embedding"])

        # Simulate a failed vector write after the parent content has been updated.
        with patch.object(store, "upsert_entry_embedding", return_value=False):
            try:
                edit_entry_for_user(store, user_id, entry.id, content="This edit must roll back.")
            except EntryEmbeddingError:
                pass
            else:
                raise AssertionError("Expected an embedding write failure.")
        persisted = store.get_entry(user_id, entry.id)
        assert persisted is not None and persisted.content == changed.content

        deleted = store.delete_entry(user_id, entry.id)
        assert deleted
        assert read_embedding(store, entry.id) is None
    finally:
        with store._connect() as conn:
            conn.execute("DELETE FROM users WHERE id = %s", (user_id,))

    print("Entry embedding creation, regeneration, metadata, rollback, and deletion passed.")


if __name__ == "__main__":
    main()
