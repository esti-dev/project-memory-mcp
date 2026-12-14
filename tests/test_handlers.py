"""Tests for project_memory.handlers (the logic behind the tools)."""

import logging

import pytest

from project_memory.handlers import Handlers, error_response, to_project_path
from project_memory.service import DecisionService


@pytest.fixture
def handlers(storage, drafts, tmp_path):
    return Handlers(DecisionService(storage, drafts), tmp_path)


VALID = {
    "title": "Use JWT for auth",
    "decision": "Use JWT tokens instead of server sessions.",
    "reason": "Stateless scaling across servers.",
    "rejected_alternatives": ["Server-side sessions: need shared storage"],
    "affected_files": ["src/auth.py"],
    "tags": ["auth"],
}


def ok(response):
    """Check that an answer is a success and return its text."""
    assert response["ok"] is True, response
    assert set(response) == {"ok", "result"}
    return response["result"]


def error_of(response):
    """Check that an answer is a failure and return its error part."""
    assert response["ok"] is False, response
    assert set(response) == {"ok", "error"}
    assert set(response["error"]) == {"code", "message", "hint"}
    return response["error"]


def draft_id_from(response):
    return ok(response).split("Draft ")[1].split(" ")[0]


# ---------- propose / confirm / cancel ----------

def test_propose_returns_a_draft_and_instructions(handlers, storage):
    text = ok(handlers.propose(**VALID))
    assert "NOTHING IS SAVED YET" in text
    assert "explicitly approves" in text
    assert storage.load_all().decisions == []


def test_confirm_saves_and_describes(handlers, storage):
    draft_id = draft_id_from(handlers.propose(**VALID))
    text = ok(handlers.confirm(draft_id))
    assert text.startswith("Saved.")
    assert "[0001] Use JWT for auth" in text
    assert len(storage.load_all().decisions) == 1


def test_cancel_discards(handlers):
    draft_id = draft_id_from(handlers.propose(**VALID))
    assert "discarded" in ok(handlers.cancel(draft_id))
    assert error_of(handlers.confirm(draft_id))["code"] == "DRAFT_NOT_FOUND"


# ---------- structured errors ----------

def test_hebrew_is_a_structured_error(handlers):
    error = error_of(handlers.propose(**{**VALID, "title": "שימוש ב JWT"}))
    assert error["code"] == "NOT_ENGLISH"
    assert "translate it to English" in error["message"]
    assert "propose_decision" in error["hint"]


def test_short_title_is_a_structured_error(handlers):
    error = error_of(handlers.propose(**{**VALID, "title": "ab"}))
    assert error["code"] == "INVALID_INPUT"
    assert "title" in error["message"]


def test_confirm_unknown_draft(handlers):
    assert error_of(handlers.confirm("deadbeef"))["code"] == "DRAFT_NOT_FOUND"


def test_cancel_unknown_draft(handlers):
    assert error_of(handlers.cancel("deadbeef"))["code"] == "DRAFT_NOT_FOUND"


def test_supersede_of_missing_decision(handlers):
    error = error_of(handlers.propose(**VALID, supersedes="0009"))
    assert error["code"] == "DECISION_NOT_FOUND"


def test_every_error_has_a_message_and_a_hint(handlers):
    responses = [
        handlers.propose(**{**VALID, "title": "ab"}),
        handlers.propose(**{**VALID, "title": "שימוש ב JWT"}),
        handlers.confirm("deadbeef"),
        handlers.propose(**VALID, supersedes="0009"),
    ]
    for response in responses:
        error = error_of(response)
        assert error["code"] and error["message"] and error["hint"]


def test_unexpected_error_is_hidden_from_the_model_but_logged(handlers, monkeypatch, caplog):
    def broken():
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(handlers.service.decisions, "load_all", broken)
    with caplog.at_level(logging.ERROR, logger="project_memory"):
        error = error_of(handlers.search("jwt"))

    assert error["code"] == "INTERNAL_ERROR"
    assert "secret internal detail" not in str(error)
    assert "secret internal detail" in caplog.text


def test_error_response_never_raises_on_unknown_errors():
    assert error_response(KeyError("x"))["error"]["code"] == "INTERNAL_ERROR"


# ---------- superseding ----------

def test_propose_mentions_replacement(handlers):
    handlers.confirm(draft_id_from(handlers.propose(**VALID)))
    text = ok(handlers.propose(**{**VALID, "title": "Use sessions again"}, supersedes="0001"))
    assert "REPLACE decision 0001" in text


# ---------- search / file / conflict ----------

def test_search_finds_a_saved_decision(handlers):
    handlers.confirm(draft_id_from(handlers.propose(**VALID)))
    assert "[0001]" in ok(handlers.search("jwt"))


def test_search_without_results_says_so(handlers):
    assert ok(handlers.search("kubernetes")) == "No matching decisions were found."


def test_search_adds_a_warning_for_damaged_files(handlers, storage):
    handlers.confirm(draft_id_from(handlers.propose(**VALID)))
    (storage.root / "0002-broken.md").write_text("garbage", encoding="utf-8")
    text = ok(handlers.search("jwt"))
    assert text.startswith("Warning: 1 decision file")
    assert "[0001]" in text


def test_for_file_accepts_an_absolute_path_inside_the_project(handlers, tmp_path):
    handlers.confirm(draft_id_from(handlers.propose(**VALID)))
    text = ok(handlers.for_file(str(tmp_path / "src" / "auth.py")))
    assert "[0001]" in text


def test_for_file_without_decisions(handlers):
    assert ok(handlers.for_file("src/other.py")) == "No decisions affect src/other.py."


def test_check_conflict_shows_red_flag(handlers):
    handlers.confirm(draft_id_from(handlers.propose(**VALID)))
    text = ok(handlers.check_conflict("switch auth to sessions", ["src/auth.py"]))
    assert "RED FLAG" in text
    assert "[0001]" in text


# ---------- paths ----------

def test_to_project_path_makes_inside_paths_relative(tmp_path):
    assert to_project_path(str(tmp_path / "src" / "a.py"), tmp_path) == "src/a.py"


def test_to_project_path_keeps_outside_and_relative_paths(tmp_path):
    assert to_project_path("src/a.py", tmp_path) == "src/a.py"
    outside = "C:/somewhere/else/a.py"
    assert to_project_path(outside, tmp_path) == outside

# ---------- size limits ----------

def test_huge_limit_is_clamped(handlers):
    from project_memory.handlers import clamp_limit
    assert clamp_limit(100000) == 50
    assert clamp_limit(0) == 1
    assert clamp_limit(-5) == 1
    assert clamp_limit(7) == 7


def test_too_long_text_field_is_rejected(handlers):
    error = error_of(handlers.propose(**{**VALID, "reason": "x" * 2001}))
    assert error["code"] == "INVALID_INPUT"
    assert "reason" in error["message"]


def test_too_many_tags_are_rejected(handlers):
    error = error_of(handlers.propose(**{**VALID, "tags": [f"t{i}" for i in range(21)]}))
    assert error["code"] == "INVALID_INPUT"


def test_too_long_list_item_is_rejected(handlers):
    error = error_of(handlers.propose(**{**VALID, "rejected_alternatives": ["x" * 301]}))
    assert error["code"] == "INVALID_INPUT"


def test_too_long_query_is_rejected(handlers):
    error = error_of(handlers.search("x" * 501))
    assert error["code"] == "INVALID_INPUT"


def test_long_output_is_truncated_with_a_note():
    from project_memory.handlers import cap_text
    text = "\n\n".join(["block " * 200] * 40)
    result = cap_text(text)
    assert len(result) < len(text)
    assert "[TRUNCATED" in result


def test_short_output_is_untouched():
    from project_memory.handlers import cap_text
    assert cap_text("hello") == "hello"

# ---------- timeout ----------

def test_slow_tool_returns_a_timeout_error(storage, drafts, tmp_path, monkeypatch):
    import time

    slow = Handlers(DecisionService(storage, drafts), tmp_path, timeout=0.05)
    monkeypatch.setattr(storage, "load_all", lambda: time.sleep(0.5))

    error = error_of(slow.search("jwt"))

    assert error["code"] == "TIMEOUT"
    assert "search_decisions" in error["hint"]