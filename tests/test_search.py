"""Tests for project_memory.search."""

import pytest

from project_memory.errors import InvalidDecisionFileError
from project_memory.models import Decision, DecisionStatus
from project_memory.search import (
    decisions_for_file,
    path_matches,
    search,
    tokenize,
    warning_for,
)


def make(decision_id, title="Some title", decision="Some decision text.",
         reason="Some reason text.", **extra):
    """Build a valid decision; each test changes only what it cares about."""
    return Decision(id=decision_id, title=title, decision=decision, reason=reason, **extra)


def ids(hits):
    return [hit.decision.id for hit in hits]


# ---------- tokenize ----------

def test_tokenize_splits_and_drops_noise():
    assert tokenize("Use JWT for the auth.py file") == ["use", "jwt", "auth", "py", "file"]


def test_tokenize_empty_text():
    assert tokenize("") == []
    assert tokenize("!!! ...") == []


# ---------- search: matching ----------

def test_finds_by_title():
    assert ids(search([make("0001", title="Use Redis cache")], "redis")) == ["0001"]


def test_finds_by_tag():
    hits = search([make("0001", tags=["security"])], "security")
    assert ids(hits) == ["0001"]
    assert hits[0].matched == ["tags"]


def test_finds_by_file_name():
    hits = search([make("0001", affected_files=["src/auth.py"])], "auth")
    assert ids(hits) == ["0001"]
    assert hits[0].matched == ["files"]


def test_prefix_match_is_worth_half():
    hits = search([make("0001", title="Authentication with JWT")], "auth")
    assert ids(hits) == ["0001"]
    assert hits[0].score == 2.5  # title weight 5 x 0.5


def test_short_words_are_not_prefix_matched():
    assert search([make("0001", title="Redis cache")], "re") == []


def test_exact_match_beats_prefix_match():
    older = make("0001", title="Auth tokens")
    newer = make("0002", title="Authentication tokens")
    assert ids(search([older, newer], "auth")) == ["0001", "0002"]


def test_decision_without_any_match_is_left_out():
    assert search([make("0001", title="Use Redis")], "kubernetes") == []


def test_title_outranks_reason():
    in_reason = make("0001", reason="We evaluated redis for sessions.")
    in_title = make("0002", title="Use Redis cache")
    assert ids(search([in_reason, in_title], "redis")) == ["0002", "0001"]


def test_matched_parts_are_reported():
    decision = make("0001", title="Use Redis", reason="Redis is fast.")
    hit = search([decision], "redis")[0]
    assert hit.matched == ["title", "reason"]
    assert hit.score == 6.0  # title 5 + reason 1


def test_repeated_words_in_the_query_do_not_inflate_the_score():
    decision = make("0001", title="Use Redis")
    assert search([decision], "redis redis")[0].score == search([decision], "redis")[0].score


# ---------- search: filters ----------

def test_inactive_decisions_are_hidden_by_default():
    revoked = make("0001", title="Use Redis", status=DecisionStatus.REVOKED)
    assert search([revoked], "redis") == []
    assert ids(search([revoked], "redis", include_inactive=True)) == ["0001"]


def test_tag_filter_requires_all_tags():
    both = make("0001", tags=["auth", "api"])
    one = make("0002", tags=["auth"])
    assert ids(search([both, one], tags=["auth", "api"])) == ["0001"]


def test_tag_filter_ignores_case_and_spaces():
    assert ids(search([make("0001", tags=["auth"])], tags=[" AUTH "])) == ["0001"]


def test_tag_filter_without_query_lists_newest_first():
    first = make("0001", tags=["auth"])
    second = make("0002", tags=["auth"])
    assert ids(search([first, second], tags=["auth"])) == ["0002", "0001"]


# ---------- search: order and limit ----------

def test_empty_query_lists_newest_first():
    decisions = [make("0001"), make("0002"), make("0003")]
    assert ids(search(decisions)) == ["0003", "0002", "0001"]


def test_equal_scores_put_the_newest_first():
    decisions = [make("0001", title="Use Redis"), make("0002", title="Use Redis")]
    assert ids(search(decisions, "redis")) == ["0002", "0001"]


def test_limit_keeps_the_best_results():
    decisions = [make("0001"), make("0002"), make("0003")]
    assert ids(search(decisions, limit=2)) == ["0003", "0002"]


# ---------- paths ----------

@pytest.mark.parametrize(
    ("pattern", "file_path", "expected"),
    [
        ("src/auth.py", "src/auth.py", True),
        ("src/auth.py", "SRC\\Auth.py", True),
        ("./src/auth.py", "src/auth.py", True),
        ("src/auth", "src/auth/login.py", True),
        ("src/auth/", "src/auth/login.py", True),
        ("src/auth", "src/authors/x.py", False),
        ("src/*.py", "src/auth.py", True),
        ("src/*.py", "docs/a.py", False),
        ("src/auth.py", "src/auth.pyc", False),
    ],
)
def test_path_matches(pattern, file_path, expected):
    assert path_matches(pattern, file_path) is expected


# ---------- decisions for a file ----------

def test_finds_decisions_that_cover_the_file():
    auth = make("0001", affected_files=["src/auth.py"])
    db = make("0002", affected_files=["src/db.py"])
    assert [d.id for d in decisions_for_file([auth, db], "src/auth.py")] == ["0001"]


def test_folder_in_a_decision_covers_files_inside_it():
    decision = make("0001", affected_files=["src/auth"])
    assert len(decisions_for_file([decision], "src/auth/login.py")) == 1


def test_inactive_decisions_are_hidden_unless_requested():
    old = make("0001", affected_files=["src/auth.py"], status=DecisionStatus.REVOKED)
    assert decisions_for_file([old], "src/auth.py") == []
    assert len(decisions_for_file([old], "src/auth.py", include_inactive=True)) == 1


def test_decisions_for_file_are_newest_first():
    first = make("0001", affected_files=["src/auth.py"])
    second = make("0002", affected_files=["src/auth.py"])
    assert [d.id for d in decisions_for_file([first, second], "src/auth.py")] == ["0002", "0001"]


# ---------- warnings ----------

def test_no_problems_means_no_warning():
    assert warning_for([]) is None


def test_warning_names_the_file_and_the_reason():
    problem = InvalidDecisionFileError("C:/x/.decisions/0002-foo.md", "bad front matter")
    message = warning_for([problem])
    assert "1 decision file could not be read and was skipped" in message
    assert "0002-foo.md" in message
    assert "bad front matter" in message


def test_warning_uses_plural_for_several_files():
    problems = [
        InvalidDecisionFileError("a/0002-x.md", "r1"),
        InvalidDecisionFileError("a/0003-y.md", "r2"),
    ]
    assert "2 decision files could not be read and were skipped" in warning_for(problems)