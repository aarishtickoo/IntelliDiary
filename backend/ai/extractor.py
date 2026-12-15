from __future__ import annotations

from datetime import date
import json
import os
import re
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from groq import APIConnectionError, APIStatusError, BadRequestError, Groq, RateLimitError
from pydantic import ValidationError

from backend.schema import EntryLikedItems

load_dotenv()

DEFAULT_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
DEFAULT_TRACE_PATH = Path("traces/extractions.jsonl")
DEFAULT_RULES_PATH = Path(__file__).resolve().parent / "prompts" / "extraction_rules.md"

FALLBACK_SYSTEM_PROMPT = """You are a careful diary extraction assistant for Project IntelliDiary.
Given a single diary entry, extract ONLY items that the writer genuinely LIKED or enjoyed.
Allowed categories: place, food, movie, song, book, other.
Ignore things merely disliked, complained about, felt neutral toward, or mentioned in passing without liking.
If nothing was genuinely liked, return an empty items list.
"""


def load_extraction_rules(rules_path: Path = DEFAULT_RULES_PATH) -> str:
    if rules_path.exists():
        content = rules_path.read_text(encoding="utf-8").strip()
        if content:
            return content
    return FALLBACK_SYSTEM_PROMPT


def _build_json_schema() -> dict[str, Any]:
    """Build a JSON schema compatible with Groq strict structured outputs."""
    schema = EntryLikedItems.model_json_schema()

    def _normalize_strict_schema(node: Any) -> Any:
        if isinstance(node, dict):
            if node.get("type") == "object":
                props = node.get("properties")
                if isinstance(props, dict):
                    node["required"] = list(props.keys())
                node["additionalProperties"] = False
            for value in node.values():
                _normalize_strict_schema(value)
        elif isinstance(node, list):
            for item in node:
                _normalize_strict_schema(item)
        return node

    return _normalize_strict_schema(schema)


_MAX_API_ATTEMPTS = 3
_RETRY_AFTER_RE = re.compile(r"try again in ([0-9]+(?:\.[0-9]+)?)(ms|s)\b", re.IGNORECASE)


def _error_code(exc: APIStatusError) -> str:
    body = exc.body
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            return str(error.get("code") or "")
    return ""


def _retry_delay_seconds(exc: Exception, attempt: int) -> float:
    """Honor Groq's retry hint when present, otherwise back off."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is not None:
        retry_after = headers.get("retry-after")
        if retry_after:
            try:
                return float(retry_after) + 0.25
            except ValueError:
                pass
    message = str(exc)
    match = _RETRY_AFTER_RE.search(message)
    if match:
        delay = float(match.group(1))
        if match.group(2).lower() == "ms":
            delay /= 1000.0
        return delay + 0.25
    return min(20.0, 2.0 ** attempt)


def _is_retryable_api_error(exc: Exception) -> bool:
    if isinstance(exc, (RateLimitError, APIConnectionError)):
        return True
    if isinstance(exc, BadRequestError) and _error_code(exc) == "json_validate_failed":
        # gpt-oss sometimes spends max_completion_tokens on reasoning and
        # returns an empty body, which Groq reports as json_validate_failed
        # with failed_generation "".
        return True
    if isinstance(exc, APIStatusError) and exc.status_code >= 500:
        return True
    return False


def _append_trace(trace_path: Path | None, record: dict[str, Any]) -> None:
    if trace_path is None:
        return
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    with trace_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


class DiaryExtractor:
    def __init__(
        self,
        api_key: str | None = None,
        model: str = DEFAULT_MODEL,
        trace_path: Path | None = DEFAULT_TRACE_PATH,
        rules_path: Path = DEFAULT_RULES_PATH,
    ) -> None:
        resolved_key = api_key or os.getenv("GROQ_API_KEY")
        if not resolved_key:
            raise ValueError("GROQ_API_KEY is not set. Export it or pass api_key=...")
        self.client = Groq(api_key=resolved_key)
        self.model = model
        self.trace_path = trace_path
        self.system_prompt = load_extraction_rules(rules_path)
        self._json_schema = _build_json_schema()

    def extract(
        self,
        entry_id: str,
        text: str,
        entry_date: str | None = None,
        existing_candidates: list[str] | None = None,
    ) -> EntryLikedItems:
        user_payload: dict[str, Any] = {
            "entry_id": entry_id,
            "entry_date": entry_date,
            "diary_text": text,
        }
        if existing_candidates:
            user_payload["known_canonical_names"] = existing_candidates

        use_strict = self.model in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}
        # gpt-oss defaults to medium reasoning. Those tokens count against
        # max_completion_tokens; when they consume the budget the JSON body is
        # empty and Groq returns 400 json_validate_failed (failed_generation "").
        # Keep medium for the first attempts (low effort under-extracts). If the
        # failure repeats, the last attempt drops to low so a JSON body is emitted.
        response = None
        last_api_error: Exception | None = None
        for attempt in range(1, _MAX_API_ATTEMPTS + 1):
            request_kwargs: dict[str, Any] = {}
            if (
                self.model.startswith("openai/gpt-oss")
                and attempt == _MAX_API_ATTEMPTS
                and isinstance(last_api_error, BadRequestError)
                and _error_code(last_api_error) == "json_validate_failed"
            ):
                request_kwargs["reasoning_effort"] = "low"
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    temperature=0.1,
                    max_completion_tokens=2048,
                    messages=[
                        {"role": "system", "content": self.system_prompt},
                        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                    ],
                    response_format={
                        "type": "json_schema",
                        "json_schema": {
                            "name": "diary_extraction_result",
                            "strict": use_strict,
                            "schema": self._json_schema,
                        },
                    },
                    **request_kwargs,
                )
                break
            except (APIStatusError, APIConnectionError) as exc:
                last_api_error = exc
                if attempt >= _MAX_API_ATTEMPTS or not _is_retryable_api_error(exc):
                    _append_trace(
                        self.trace_path,
                        {
                            "entry_id": entry_id,
                            "model": self.model,
                            "status": "error",
                            "error_type": type(exc).__name__,
                            "error": str(exc),
                            "attempts": attempt,
                        },
                    )
                    raise
                time.sleep(_retry_delay_seconds(exc, attempt))

        if response is None:
            raise RuntimeError(f"No response for {entry_id}") from last_api_error

        raw_content = response.choices[0].message.content or ""
        try:
            parsed_dict = json.loads(raw_content)
            parsed_dict["entry_id"] = entry_id
            result = EntryLikedItems.model_validate(parsed_dict)

            if entry_date is not None:
                parsed_date = date.fromisoformat(entry_date)
                for item in result.items:
                    if item.visit_date is None:
                        item.visit_date = parsed_date

            _append_trace(
                self.trace_path,
                {
                    "entry_id": entry_id,
                    "model": self.model,
                    "status": "ok",
                    "raw_content": raw_content,
                    "extracted": result.model_dump(mode="json"),
                },
            )
            return result
        except (json.JSONDecodeError, ValidationError) as exc:
            _append_trace(
                self.trace_path,
                {
                    "entry_id": entry_id,
                    "model": self.model,
                    "status": "error",
                    "error": str(exc),
                    "raw_content": raw_content,
                },
            )
            raise
