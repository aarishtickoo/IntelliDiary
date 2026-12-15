"""Run with python -m backend.smokeScripts.smoke_semantic_search against a development database."""

from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app import app, store
from backend.store import MIN_SIMILARITY

SEARCH_PATH = "/api/entries/search"


def signup(client: TestClient, email: str) -> dict[str, str]:
    response = client.post("/api/auth/signup", json={"email": email, "password": str(uuid4())})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def create_entry(client: TestClient, headers: dict[str, str], title: str, content: str) -> dict:
    response = client.post("/api/entries", headers=headers, json={"title": title, "content": content})
    assert response.status_code == 201
    return response.json()


def main() -> None:
    email = f"semantic-smoke-{uuid4()}@example.invalid"
    other_email = f"semantic-smoke-{uuid4()}@example.invalid"
    query = "I practised classical piano and learned a Chopin nocturne."
    unrelated_text = "A capacitor discharges exponentially in an RC circuit."

    try:
        with TestClient(app) as client, patch.object(store, "min_similarity", MIN_SIMILARITY):
            owner = signup(client, email)
            other_user = signup(client, other_email)
            relevant = create_entry(client, owner, "Piano practice", query)
            related = create_entry(client, owner, "Piano lesson", "At my piano lesson I worked on playing Chopin's nocturnes.")
            create_entry(client, owner, "Electronics notes", unrelated_text)
            foreign = create_entry(client, other_user, "Another user's piano practice", query)

            assert client.get(SEARCH_PATH, params={"q": query}).status_code == 401
            for invalid in ({}, {"q": ""}, {"q": "   "}, {"q": query, "top_k": 0}, {"q": query, "top_k": 51}):
                assert client.get(SEARCH_PATH, headers=owner, params=invalid).status_code == 422

            response = client.get(SEARCH_PATH, headers=owner, params={"q": query})
            assert response.status_code == 200
            results = response.json()
            assert [match["entry"] for match in results] == [relevant, related]
            assert results[0]["similarity"] > results[1]["similarity"]
            assert all(match["similarity"] >= MIN_SIMILARITY for match in results)

            limited = client.get(SEARCH_PATH, headers=owner, params={"q": query, "top_k": 1})
            assert limited.status_code == 200
            assert [match["entry"]["id"] for match in limited.json()] == [relevant["id"]]

            isolated = client.get(SEARCH_PATH, headers=other_user, params={"q": query})
            assert isolated.status_code == 200
            assert [match["entry"] for match in isolated.json()] == [foreign]

            deleted = client.delete(f"/api/entries/{foreign['id']}", headers=other_user)
            assert deleted.status_code == 204
            create_entry(client, other_user, "Electronics notes", unrelated_text)
            no_matches = client.get(SEARCH_PATH, headers=other_user, params={"q": query})
            assert no_matches.status_code == 200
            assert no_matches.json() == []
    finally:
        with store._connect() as conn:
            conn.execute("DELETE FROM users WHERE email IN (%s, %s)", (email, other_email))

    print("Semantic search relevance, threshold, empty results, ordering, limits, validation, and user isolation passed.")


if __name__ == "__main__":
    main()
