from backend.schema import EntryLikedItems
from backend.store import DiaryStore


def main() -> None:
    store = DiaryStore(":memory:")

    e1 = EntryLikedItems(
        entry_id="entry_001",
        items=[
            {
                "category": "place",
                "name": "Carnatic Cafe",
                "canonical_name": "carnatic cafe",
                "liked_summary": "Crisp masala dosa",
                "sub_tags": ["gk2", "south indian"],
                "visit_date": "2026-11-10",
                "quote": "Loved the masala dosa at Carnatic Cafe",
            }
        ],
    )
    e2 = EntryLikedItems(
        entry_id="entry_002",
        items=[
            {
                "category": "place",
                "name": "Carnatic Cafe",
                "canonical_name": "carnatic cafe",
                "liked_summary": "Strong filter kaapi",
                "sub_tags": ["coffee"],
                "visit_date": "2026-11-28",
                "quote": "Went back for filter kaapi",
            }
        ],
    )

    print("Run 1:", store.save_extraction_result(user_id=1, result=e1))
    print("Run 1 repeat (idempotent):", store.save_extraction_result(user_id=1, result=e1))
    print("Run 2 (append visit):", store.save_extraction_result(user_id=1, result=e2))
    print("Stored items:", store.list_items(user_id=1))


if __name__ == "__main__":
    main()
