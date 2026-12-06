"""Data models for Project Memory MCP.

Defines what a "decision" is, what a "draft" is, and the rules each must follow.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field, field_validator

from project_memory.config import (
    ENGLISH_MIN_RATIO,
    MAX_FIELD_LENGTH,
    MAX_LIST_ITEM_LENGTH,
    MAX_LIST_ITEMS,
    TITLE_MAX_LENGTH,
    TITLE_MIN_LENGTH,
)
from project_memory.errors import NotEnglishError


class DecisionStatus(str, Enum):
    """The life-cycle state of a decision."""

    ACTIVE = "active"
    SUPERSEDED = "superseded"
    REVOKED = "revoked"


def is_mostly_english(text: str) -> bool:
    """Return True if the letters in `text` are mostly Latin (English) letters.

    Digits, punctuation, spaces and code symbols are ignored, so a sentence like
    "Use Redis 7.2 for caching (see auth.py)" passes.
    """
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return True  # nothing to judge, e.g. only numbers or symbols
    latin = sum(1 for ch in letters if ch.isascii())
    return latin / len(letters) >= ENGLISH_MIN_RATIO


class DecisionContent(BaseModel):
    """The written content of a decision. Shared by Decision and Draft."""

    title: str = Field(min_length=TITLE_MIN_LENGTH, max_length=TITLE_MAX_LENGTH)
    decision: str = Field(min_length=3, max_length=MAX_FIELD_LENGTH)
    reason: str = Field(min_length=3, max_length=MAX_FIELD_LENGTH)
    rejected_alternatives: list[str] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    affected_files: list[str] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    tags: list[str] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)

    @field_validator("title", "decision", "reason")
    @classmethod
    def _text_must_be_english(cls, value: str, info) -> str:
        if not is_mostly_english(value):
            raise NotEnglishError(info.field_name)
        return value.strip()

    @field_validator("rejected_alternatives")
    @classmethod
    def _alternatives_must_be_english(cls, values: list[str]) -> list[str]:
        for item in values:
            if not is_mostly_english(item):
                raise NotEnglishError("rejected_alternatives")
        return [item.strip() for item in values]

    @field_validator("tags")
    @classmethod
    def _normalize_tags(cls, values: list[str]) -> list[str]:
        cleaned = {tag.strip().lower() for tag in values if tag.strip()}
        return sorted(cleaned)

    @field_validator("affected_files")
    @classmethod
    def _normalize_paths(cls, values: list[str]) -> list[str]:
        return [path.strip().replace("\\", "/") for path in values if path.strip()]
    
    @field_validator("rejected_alternatives", "affected_files", "tags")
    @classmethod
    def _items_must_be_short(cls, values: list[str], info) -> list[str]:
        for item in values:
            if len(item) > MAX_LIST_ITEM_LENGTH:
                raise ValueError(
                    f"each item in {info.field_name} must be at most {MAX_LIST_ITEM_LENGTH} characters"
                )
        return values


class Decision(DecisionContent):
    """A saved decision."""

    id: str = Field(pattern=r"^\d{4}$")
    status: DecisionStatus = DecisionStatus.ACTIVE
    created: date = Field(default_factory=date.today)
    superseded_by: str | None = Field(default=None, pattern=r"^\d{4}$")


class Draft(BaseModel):
    """A proposed decision waiting for the user's approval."""

    draft_id: str
    content: DecisionContent
    supersedes: str | None = Field(default=None, pattern=r"^\d{4}$")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))