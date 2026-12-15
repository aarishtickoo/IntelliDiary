from backend.ai.extractor import DiaryExtractor
from backend.store import DiaryStore


def main() -> None:
    extractor = DiaryExtractor()
    store = DiaryStore(":memory:")

    samples = [
        (
            "syn_001",
            "2026-11-10",
            "Went to Carnatic Cafe in GK2. Crisp masala dosa and strong filter kaapi.",
        ),
        (
            "syn_002",
            "2026-11-28",
            "Stuck in terrible traffic for 45 mins, which was annoying, but loved the cold brew at Subko.",
        ),
        (
            "syn_003",
            "2026-11-28",
            "Watched a dull movie tonight and hated the noisy theatre.",
        ),
    ]

    for entry_id, entry_date, text in samples:
        extracted = extractor.extract(entry_id=entry_id, text=text, entry_date=entry_date)
        write_status = store.save_extraction_result(user_id=1, result=extracted)
        print(f"{entry_id} -> {write_status} | items={[i.canonical_name for i in extracted.items]}")

    print("Stored items:", store.list_items(user_id=1))


if __name__ == "__main__":
    main()
