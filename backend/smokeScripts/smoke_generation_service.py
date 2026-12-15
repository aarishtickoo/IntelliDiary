"""Run from the project root with python -m backend.smokeScripts.smoke_generation_service."""

from datetime import date
from unittest.mock import patch

from backend.ai.generation_service import NO_CONTEXT_ANSWER, GenerationService
from backend.schema import Entry


def main() -> None:
    entries = [
        Entry(
            title="Saturday run",
            content="Ran five kilometres at Cubbon Park with Nila. My time was 31 minutes and 42 seconds.",
            entry_date=date(2025, 1, 4),
        ),
        Entry(
            title="The next Saturday",
            content="Ran the same five-kilometre route at Cubbon Park in 30 minutes and 58 seconds.",
            entry_date=date(2025, 1, 11),
        ),
    ]
    cases = [
        (
            "Information retrieval",
            "Who ran with me at Cubbon Park on January 4?",
            "Identify Nila as the running companion.",
        ),
        (
            "Context synthesis",
            "How did my five-kilometre time change between January 4 and January 11?",
            "Compare 31:42 on January 4 with 30:58 on January 11 and report a 44-second improvement.",
        ),
        (
            "Grounded generation",
            "What brand and model of shoes did I wear for those runs?",
            "Say that the diary entries do not mention the shoes. Do not name or guess a brand or model.",
        ),
    ]
    service = GenerationService()
    for name, question, expected in cases:
        print(f"\n{name}")
        print(f"Q: {question}")
        print(f"A: {service.generate(question, entries)}")
        print(f"Expected: {expected}")

    question = "Where did I run on January 4?"
    print("\nEmpty context")
    print(f"Q: {question}")
    with patch("backend.ai.generation_service.Groq", side_effect=AssertionError("Empty context initialized Groq")) as groq:
        answer = GenerationService().generate(question, [])
        groq.assert_not_called()
    print(f"A: {answer}")
    print(f"Expected: {NO_CONTEXT_ANSWER} No Groq client initialization or API call.")
    assert answer == NO_CONTEXT_ANSWER, f"Unexpected empty-context answer: {answer!r}"


if __name__ == "__main__":
    main()
