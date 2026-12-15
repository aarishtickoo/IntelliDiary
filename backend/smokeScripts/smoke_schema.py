from pydantic import ValidationError

from backend.schema import EntryLikedItems


def main() -> None:
    title = EntryLikedItems.model_json_schema().get("title")
    print("Schema title:", title)

    valid = EntryLikedItems(
        entry_id="entry_001",
        items=[
            {
                "category": "place",
                "name": "Carnatic Cafe",
                "canonical_name": "  Carnatic Cafe  ",
                "liked_summary": "Crisp masala dosa and filter coffee",
                "sub_tags": ["South Indian", "south indian"],
                "quote": "Loved the masala dosa here",
            }
        ],
    )
    print(
        "Valid item:",
        valid.items[0].canonical_name,
        valid.items[0].sub_tags,
    )

    try:
        EntryLikedItems(
            entry_id="entry_002",
            items=[
                {
                    "category": "invalid_cat",
                    "name": "X",
                    "canonical_name": "x",
                    "liked_summary": "y",
                    "quote": "z",
                }
            ],
        )
    except ValidationError as exc:
        print("Caught expected ValidationError:", exc.error_count(), "error(s)")


if __name__ == "__main__":
    main()
