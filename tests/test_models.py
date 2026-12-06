"""Tests for project_memory.models."""

from datetime import date

import pytest
from pydantic import ValidationError

from project_memory.errors import NotEnglishError
from project_memory.models import (
    Decision,
    DecisionContent,
    DecisionStatus,
    Draft,
    is_mostly_english,
)


def make_content(**overrides):
    """Build valid decision content, letting a test change only what it cares about."""
    data = {
        "title": "Use JWT for auth",
        "decision": "Use JWT tokens instead of server sessions.",
        "reason": "Stateless scaling across servers.",
    }
    data.update(overrides)
    return data


# ---------- is_mostly_english ----------

def test_english_sentence_passes():
    assert is_mostly_english("Use Redis for caching") is True


def test_hebrew_sentence_fails():
    assert is_mostly_english("שימוש ב רדיס למטמון") is False


def test_numbers_and_symbols_only_pass():
    assert is_mostly_english("123 -> 456 (v2.0)") is True


def test_english_with_code_symbols_passes():
    assert is_mostly_english("Use Redis 7.2 for caching (see auth.py)") is True


def test_mixed_text_mostly_english_passes():
    # One Hebrew word inside a long English sentence is still mostly English.
    assert is_mostly_english("We chose this approach after long discussion שלום") is True


# ---------- DecisionContent ----------

def test_valid_content_is_created():
    content = DecisionContent(**make_content())
    assert content.title == "Use JWT for auth"
    assert content.tags == []
    assert content.affected_files == []


def test_text_is_stripped():
    content = DecisionContent(**make_content(title="  Use JWT for auth  "))
    assert content.title == "Use JWT for auth"


def test_too_short_title_is_rejected():
    with pytest.raises(ValidationError):
        DecisionContent(**make_content(title="ab"))


def test_too_long_title_is_rejected():
    with pytest.raises(ValidationError):
        DecisionContent(**make_content(title="x" * 121))


def test_hebrew_title_is_rejected():
    with pytest.raises(NotEnglishError) as error:
        DecisionContent(**make_content(title="שימוש ב JWT"))
    assert error.value.field_name == "title"


def test_hebrew_reason_is_rejected():
    with pytest.raises(NotEnglishError) as error:
        DecisionContent(**make_content(reason="בגלל סקיילינג"))
    assert error.value.field_name == "reason"


def test_hebrew_alternative_is_rejected():
    with pytest.raises(NotEnglishError) as error:
        DecisionContent(**make_content(rejected_alternatives=["סשנים בשרת"]))
    assert error.value.field_name == "rejected_alternatives"

def test_tags_are_normalized():
    content = DecisionContent(**make_content(tags=[" Auth ", "auth", "API", ""]))
    assert content.tags == ["api", "auth"]


def test_windows_paths_become_forward_slashes():
    content = DecisionContent(**make_content(affected_files=["src\\auth.py", "  "]))
    assert content.affected_files == ["src/auth.py"]


def test_default_lists_are_not_shared():
    first = DecisionContent(**make_content())
    second = DecisionContent(**make_content())
    first.tags.append("x")
    assert second.tags == []


# ---------- Decision ----------

def test_decision_defaults():
    decision = Decision(id="0001", **make_content())
    assert decision.status == DecisionStatus.ACTIVE
    assert decision.created == date.today()
    assert decision.superseded_by is None


def test_decision_id_must_be_four_digits():
    for bad_id in ["1", "001", "00001", "abcd", ""]:
        with pytest.raises(ValidationError):
            Decision(id=bad_id, **make_content())


def test_superseded_by_must_be_four_digits():
    with pytest.raises(ValidationError):
        Decision(id="0001", superseded_by="2", **make_content())


def test_invalid_status_is_rejected():
    with pytest.raises(ValidationError):
        Decision(id="0001", status="actve", **make_content())


def test_status_accepts_text_value():
    decision = Decision(id="0001", status="superseded", **make_content())
    assert decision.status == DecisionStatus.SUPERSEDED


# ---------- Draft ----------

def test_draft_is_created_with_utc_time():
    draft = Draft(draft_id="abc123", content=DecisionContent(**make_content()))
    assert draft.created_at.tzinfo is not None
    assert draft.supersedes is None


def test_draft_supersedes_must_be_four_digits():
    with pytest.raises(ValidationError):
        Draft(draft_id="abc123", content=DecisionContent(**make_content()), supersedes="7")