import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from types import EllipsisType
from uuid import uuid4

from schema import Category, Entry, EntryLikedItems, EntryType, ExtractedLikedItem

DEFAULT_DB_PATH = Path("intellidiary.db")


class DiaryStore:
    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = str(db_path)
        self._memory_conn: sqlite3.Connection | None = None
        if self.db_path == ":memory:":
            self._memory_conn = sqlite3.connect(":memory:")
            self._memory_conn.row_factory = sqlite3.Row
            self._memory_conn.execute("PRAGMA foreign_keys = ON;")
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        if self._memory_conn is not None:
            return self._memory_conn
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS entries (
                    id TEXT PRIMARY KEY NOT NULL,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL DEFAULT '',
                    entry_type TEXT NOT NULL DEFAULT 'one_time'
                        CHECK (entry_type IN ('one_time', 'recurring')),
                    entry_date TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    category TEXT NOT NULL,
                    name TEXT NOT NULL,
                    canonical_name TEXT NOT NULL,
                    liked_summary TEXT NOT NULL,
                    sub_tags_json TEXT NOT NULL DEFAULT '[]',
                    needs_review INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (user_id, canonical_name)
                );

                CREATE TABLE IF NOT EXISTS item_mentions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    item_id INTEGER NOT NULL,
                    entry_id TEXT NOT NULL,
                    canonical_name TEXT NOT NULL,
                    visit_date TEXT,
                    liked_summary TEXT NOT NULL,
                    quote TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE,
                    UNIQUE (user_id, entry_id, canonical_name)
                );

                CREATE INDEX IF NOT EXISTS idx_items_user_category
                    ON items (user_id, category);

                CREATE INDEX IF NOT EXISTS idx_mentions_user_item
                    ON item_mentions (user_id, item_id);

                CREATE INDEX IF NOT EXISTS idx_entries_user_id
                    ON entries (user_id);

                """
            )

    def create_entry(self, user_id: int, entry: Entry) -> str:
        entry_id = str(uuid4())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO entries (
                    id, user_id, title, content, entry_type, entry_date
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    entry_id,
                    user_id,
                    entry.title,
                    entry.content,
                    entry.entry_type,
                    entry.entry_date.isoformat() if entry.entry_date else None,
                ),
            )
        return entry_id

    def get_entry(self, user_id: int, entry_id: str) -> Entry | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            ).fetchone()

        if row is None:
            return None
        return Entry(**(dict(row) | {"user_id": str(row["user_id"])}))

    def list_entries(self, user_id: int, entry_type: EntryType | None = None) -> list[Entry]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM entries
                WHERE user_id = ? AND (? IS NULL OR entry_type = ?)
                ORDER BY updated_at DESC, rowid DESC
                """,
                (user_id, entry_type, entry_type),
            ).fetchall()

        return [Entry(**(dict(row) | {"user_id": str(row["user_id"])})) for row in rows]

    def edit_entry(
        self,
        user_id: int,
        entry_id: str,
        *,
        title: str | None = None,
        content: str | None = None,
        entry_type: EntryType | None = None,
        entry_date: date | None | EllipsisType = ...,
    ) -> bool:
        """Apply the supplied fields. Pass entry_date=None to clear the date."""
        changes: dict[str, str | None] = {}
        if title is not None:
            changes["title"] = Entry(title=title).title
        if content is not None:
            changes["content"] = content
        if entry_type is not None:
            changes["entry_type"] = entry_type
        if not isinstance(entry_date, EllipsisType):
            changes["entry_date"] = entry_date.isoformat() if entry_date is not None else None

        with self._connect() as conn:
            if not changes:
                return conn.execute(
                    "SELECT 1 FROM entries WHERE id = ? AND user_id = ?",
                    (entry_id, user_id),
                ).fetchone() is not None

            assignments = ", ".join(f"{column} = ?" for column in changes)
            cursor = conn.execute(
                f"""
                UPDATE entries SET {assignments}, updated_at = MAX(updated_at, ?)
                WHERE id = ? AND user_id = ?
                """,
                (*changes.values(), self._entry_timestamp(), entry_id, user_id),
            )
            return cursor.rowcount == 1

    def delete_entry(self, user_id: int, entry_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            )
            return cursor.rowcount == 1

    @staticmethod
    def _entry_timestamp() -> str:
        return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(sep=" ", timespec="microseconds")

    def search_existing_items(
        self,
        user_id: int,
        query: str,
        category: Category | None = None,
        limit: int = 5,
    ) -> list[dict]:
        """Search existing canonical items for a specific user by keyword and optional category."""
        like_term = f"%{query.strip().lower()}%"
        sql = """
            SELECT id, user_id, category, name, canonical_name, liked_summary, sub_tags_json, needs_review
            FROM items
            WHERE user_id = ?
              AND (canonical_name LIKE ? OR LOWER(liked_summary) LIKE ? OR LOWER(sub_tags_json) LIKE ?)
        """
        params: list = [user_id, like_term, like_term, like_term]

        if category is not None:
            sql += " AND category = ?"
            params.append(category)

        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [self._row_to_item_dict(r) for r in rows]

    def upsert_item(self, user_id: int, entry_id: str, item: ExtractedLikedItem) -> str:
        """
        Insert a new item or append a new mention to an existing canonical item for user_id.
        Returns: 'created', 'appended', or 'skipped_duplicate'.
        """
        visit_date_str = item.visit_date.isoformat() if item.visit_date else None

        with self._connect() as conn:
            existing_mention = conn.execute(
                """
                SELECT id FROM item_mentions
                WHERE user_id = ? AND entry_id = ? AND canonical_name = ?
                """,
                (user_id, entry_id, item.canonical_name),
            ).fetchone()
            if existing_mention:
                return "skipped_duplicate"

            existing_item = conn.execute(
                """
                SELECT id, liked_summary, sub_tags_json, needs_review
                FROM items
                WHERE user_id = ? AND canonical_name = ?
                """,
                (user_id, item.canonical_name),
            ).fetchone()

            if existing_item is None:
                cursor = conn.execute(
                    """
                    INSERT INTO items (
                        user_id, category, name, canonical_name, liked_summary, sub_tags_json, needs_review
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        item.category,
                        item.name,
                        item.canonical_name,
                        item.liked_summary,
                        json.dumps(item.sub_tags),
                        int(item.needs_review),
                    ),
                )
                item_id = cursor.lastrowid
                status = "created"
            else:
                item_id = existing_item["id"]
                merged_tags = list(
                    dict.fromkeys(json.loads(existing_item["sub_tags_json"]) + item.sub_tags)
                )
                merged_summary = (
                    existing_item["liked_summary"]
                    if item.liked_summary in existing_item["liked_summary"]
                    else f"{existing_item['liked_summary']}; {item.liked_summary}"
                )
                merged_review = int(bool(existing_item["needs_review"]) or item.needs_review)

                conn.execute(
                    """
                    UPDATE items
                    SET liked_summary = ?,
                        sub_tags_json = ?,
                        needs_review = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND user_id = ?
                    """,
                    (merged_summary, json.dumps(merged_tags), merged_review, item_id, user_id),
                )
                status = "appended"

            conn.execute(
                """
                INSERT INTO item_mentions (
                    user_id, item_id, entry_id, canonical_name, visit_date, liked_summary, quote
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    item_id,
                    entry_id,
                    item.canonical_name,
                    visit_date_str,
                    item.liked_summary,
                    item.quote,
                ),
            )
            return status

    def save_extraction_result(self, user_id: int, result: EntryLikedItems) -> dict[str, str]:
        """Persist all liked items from a validated EntryLikedItems for a given user."""
        if not result.contains_liked_items or not result.items:
            return {}
        return {
            item.canonical_name: self.upsert_item(user_id, result.entry_id, item)
            for item in result.items
        }

    def list_items(self, user_id: int, category: Category | None = None) -> list[dict]:
        """Return all canonical items for user_id with their attached diary mentions."""
        with self._connect() as conn:
            if category:
                rows = conn.execute(
                    """
                    SELECT * FROM items
                    WHERE user_id = ? AND category = ?
                    ORDER BY updated_at DESC
                    """,
                    (user_id, category),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM items WHERE user_id = ? ORDER BY updated_at DESC",
                    (user_id,),
                ).fetchall()

            results = []
            for row in rows:
                item_dict = self._row_to_item_dict(row)
                mentions = conn.execute(
                    """
                    SELECT entry_id, visit_date, liked_summary, quote
                    FROM item_mentions
                    WHERE user_id = ? AND item_id = ?
                    ORDER BY COALESCE(visit_date, created_at) ASC
                    """,
                    (user_id, row["id"]),
                ).fetchall()
                item_dict["mentions"] = [dict(m) for m in mentions]
                results.append(item_dict)
            return results

    @staticmethod
    def _row_to_item_dict(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "category": row["category"],
            "name": row["name"],
            "canonical_name": row["canonical_name"],
            "liked_summary": row["liked_summary"],
            "sub_tags": json.loads(row["sub_tags_json"]),
            "needs_review": bool(row["needs_review"]),
        }
    
