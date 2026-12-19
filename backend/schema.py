from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator

Category = Literal["place", "food", "movie", "song", "book", "other"]
EntryType = Literal["one_time", "recurring"]
MessageRole = Literal["user", "assistant"]


class Entry(BaseModel):
    id: str | None = None
    user_id: str | None = None
    title: str = Field(..., min_length=1)
    content: str = ""
    entry_type: EntryType = "one_time"
    entry_date: date | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ExtractedLikedItem(BaseModel):
    category: Category
    name: str = Field(..., min_length=1, description="Display name of the liked item")
    canonical_name: str = Field(
        ...,
        min_length=1,
        description="Normalized lowercase identifier for deduplication",
    )
    liked_summary: str = Field(
        ...,
        min_length=1,
        description="Concise, objective summary of what was liked",
    )
    sub_tags: list[str] = Field(
        default_factory=list,
        description="Short attributes like city, neighbourhood, cuisine, genre, or activity",
    )
    visit_date: date | None = Field(
        default=None,
        description="ISO date (YYYY-MM-DD) of the visit or mention if known",
    )
    quote: str = Field(
        ...,
        min_length=1,
        description="Exact short quote or snippet from the diary entry",
    )
    needs_review: bool = Field(
        default=False,
        description="True if category or entity boundary is ambiguous",
    )

    @field_validator("canonical_name")
    @classmethod
    def normalize_canonical_name(cls, v: str) -> str:
        return " ".join(v.strip().lower().split())

    @field_validator("sub_tags")
    @classmethod
    def normalize_tags(cls, tags: list[str]) -> list[str]:
        cleaned = [" ".join(t.strip().lower().split()) for t in tags if t.strip()]
        return list(dict.fromkeys(cleaned))


class EntryLikedItems(BaseModel):
    entry_id: str = Field(..., min_length=1, description="Unique ID for the diary entry")
    contains_liked_items: bool = Field(
        default=True,
        description="False when an entry has no liked items (e.g., purely negative/neutral)",
    )
    items: list[ExtractedLikedItem] = Field(default_factory=list)


class Conversation(BaseModel):
    id: str | None = None
    user_id: str | None = None
    title: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Message(BaseModel):
    id: str | None = None
    conversation_id: str | None = None
    role: MessageRole
    content: str
    sequence_number: int | None = None
    created_at: datetime | None = None


class SendMessageRequest(BaseModel):
    """A question for a new or existing conversation."""

    question: str = Field(min_length=1, pattern=r"\S")
    conversation_id: str | None = None


class SendMessageResponse(BaseModel):
    """The conversation ID and generated diary answer."""

    conversation_id: str
    answer: str


class FeedbackRequest(BaseModel):
    """Feedback submitted by the authenticated user."""

    content: str = Field(min_length=1)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        """Trim feedback and reject blank submissions."""
        content = value.strip()
        if not content:
            raise ValueError("Feedback cannot be blank")
        return content


class Feedback(BaseModel):
    """A saved user feedback record."""

    id: int
    user_id: int
    content: str
    created_at: datetime
