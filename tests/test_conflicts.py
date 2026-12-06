"""Tests for project_memory.conflicts."""

from project_memory.conflicts import find_conflicts, format_report
from project_memory.errors import InvalidDecisionFileError
from project_memory.models import Decision, DecisionStatus
from project_memory.search import warning_for


def make(decision_id, title="Some title", decision="Some decision text.",
         reason="Some reason text.", **extra):
    return Decision(id=decision_id, title=title, decision=decision, reason=reason, **extra)


def ids(candidates):
    return [c.decision.id for c in candidates]


# ---------- finding ----------

def test_finds_related_decision_by_words():
    jwt = make("0001", title="Use JWT for auth")
    assert ids(find_conflicts([jwt], "add auth with sessions")) == ["0001"]


def test_unrelated_change_finds_nothing():
    assert find_conflicts([make("0001", title="Use JWT")], "paint the button blue") == []


def test_inactive_decisions_are_ignored():
    old = make("0001", title="Use JWT", status=DecisionStatus.SUPERSEDED)
    assert find_conflicts([old], "use jwt") == []


def test_file_match_alone_is_enough():
    decision = make("0001", title="Zzz", affected_files=["src/auth.py"])
    found = find_conflicts([decision], "refactor everything", files=["src/auth.py"])
    assert ids(found) == ["0001"]
    assert found[0].matched_files == ["src/auth.py"]


def test_file_match_ranks_above_words_only():
    words_only = make("0001", title="Use redis cache")
    file_match = make("0002", title="Zzz", affected_files=["src/cache.py"])
    found = find_conflicts([words_only, file_match], "change redis", files=["src/cache.py"])
    assert ids(found) == ["0002", "0001"]


def test_blank_file_entries_are_ignored():
    assert find_conflicts([make("0001", title="Zzz")], "nothing here", files=["", "  "]) == []


# ---------- rejected alternatives ----------

def test_mentioning_a_rejected_alternative_is_flagged():
    decision = make(
        "0001", title="Use JWT for auth",
        rejected_alternatives=["Server-side sessions: need shared storage"],
    )
    found = find_conflicts([decision], "switch auth to sessions")
    assert found[0].rejected_matches == ["Server-side sessions: need shared storage"]
    assert "the change mentions something this decision rejected" in found[0].reasons


def test_rejected_flag_raises_the_ranking():
    plain = make("0001", title="Use sessions")
    flagged = make("0002", title="Use JWT", rejected_alternatives=["sessions"])
    found = find_conflicts([plain, flagged], "use sessions")
    assert ids(found) == ["0002", "0001"]


def test_no_flag_when_change_does_not_mention_rejected_items():
    decision = make("0001", title="Use JWT", rejected_alternatives=["sessions"])
    assert find_conflicts([decision], "use jwt")[0].rejected_matches == []


# ---------- order and limit ----------

def test_limit_keeps_the_most_related():
    decisions = [make(f"000{i}", title="Use redis") for i in range(1, 5)]
    assert ids(find_conflicts(decisions, "redis", limit=2)) == ["0004", "0003"]


# ---------- the report ----------

def test_report_for_no_candidates_is_clear():
    text = format_report("paint the button", [])
    assert text.startswith("No active decisions related to this change were found")


def test_report_shows_decision_reason_and_red_flag():
    decision = make(
        "0001", title="Use JWT for auth", reason="Stateless scaling.",
        rejected_alternatives=["sessions"], affected_files=["src/auth.py"],
    )
    candidates = find_conflicts([decision], "use sessions in auth", files=["src/auth.py"])
    text = format_report("use sessions in auth", candidates)
    assert "[0001] Use JWT for auth" in text
    assert "Reason: Stateless scaling." in text
    assert "RED FLAG - already rejected here: sessions" in text
    assert "Touches: src/auth.py" in text


def test_report_lists_rejected_items_when_not_flagged():
    decision = make("0001", title="Use JWT", rejected_alternatives=["sessions"])
    text = format_report("use jwt", find_conflicts([decision], "use jwt"))
    assert "Rejected: sessions" in text
    assert "RED FLAG" not in text


def test_report_starts_with_the_warning_about_damaged_files():
    problem = InvalidDecisionFileError("a/0002-x.md", "bad")
    text = format_report("x", [], warning=warning_for([problem]))
    assert text.startswith("Warning: 1 decision file")