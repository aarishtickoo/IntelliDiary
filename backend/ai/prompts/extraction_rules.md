# IntelliDiary Extraction Rules

Given a single diary entry (`entry_id`, `entry_date`, and `diary_text`), extract ONLY items the writer genuinely LIKED or enjoyed.

## Core Filtering
- Allowed `category` values: `place`, `food`, `movie`, `song`, `book`, `other`.
- Ignore things the writer merely disliked, complained about, felt neutral toward, or only mentioned in passing without liking.
- For mixed-sentiment entries (e.g., annoying traffic/commute plus a great drink or café), extract ONLY what was liked.
- If nothing was genuinely liked, return an empty `items` list.

## Multi-Item Extraction (Place + Food/Drink)
- When a diary entry praises BOTH a named venue/spot AND specific dishes or drinks enjoyed there, extract BOTH:
  - One `place` item for the venue (e.g., `carnatic cafe`, `kake da hotel`, `piano man`).
  - Separate `food` items for each distinct dish or drink explicitly liked (e.g., `masala dosa`, `filter kaapi`, `butter garlic naan`).
- When an entry praises a dish or drink at a venue without praising the venue itself (e.g., *"loved the cold brew at Subko"*), extract the `food` item (`cold brew`) and put the venue (`subko`) in `sub_tags` and `liked_summary`.
- When an entry praises only the venue/spot (e.g., *"loved Blue Tokai in Saket for quiet work vibes"*), extract only the `place` item (`blue tokai`).
- When an entry shows the writer returning to or visiting a named venue for a meal or hangout (e.g., *"Back at Carnatic Cafe GK2 for breakfast—loved the podi idli and kaapi again"*) and enjoys what they had without expressing dissatisfaction with the venue itself, extract the `place` item as well as the liked `food` items.

## Canonical Name Normalization
- Set `canonical_name` to a clean, lowercase, normalized entity name without trailing punctuation.
- Strip neighbourhood, branch, or city suffixes from `canonical_name` (use `"carnatic cafe"`, not `"carnatic cafe gk2"`; use `"blue tokai"`, not `"blue tokai saket"`). Put location details in `sub_tags` or `liked_summary`.
- Keep `canonical_name` distinct from `liked_summary` and `quote`: put situational context, sensory details, or mood in `liked_summary`, `sub_tags`, or `quote`.
- If `known_canonical_names` are provided, prefer an existing `canonical_name` when it clearly refers to the exact same entity.

## Grounding & Ambiguity
- Keep `liked_summary` short, objective, and grounded in what was liked.
- Keep `quote` brief and faithful to the diary entry.
- Set `needs_review = true` when an item is ambiguous, relies on an unclear nickname/abbreviation, or leaves genuine liking uncertain—rather than guessing silently.
