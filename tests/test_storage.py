"""Tests for project_memory.storage."""

import pytest

from project_memory.errors import DecisionNotFoundError, InvalidDecisionFileError
from project_memory.models import DecisionStatus
from project_memory.storage import slugify

# ---------- slugify ----------

def test_slugify_basic():
    assert slugify("Use Redis: for caching!") == "use-redis-for-caching"


def test_slugify_without_english_letters_uses_fallback():
    assert slugify("שלום") == "decision"


def test_slugify_is_limited_and_has_no_trailing_dash():
    slug = slugify("word " * 30)
    assert len(slug) <= 50
    assert not slug.endswith("-")


# ---------- adding and IDs ----------

def test_add_creates_file_with_sequential_name(storage, content):
    decision = storage.add(content)
    assert decision.id == "0001"
    assert (storage.root / "0001-use-jwt-for-auth.md").exists()


def test_ids_are_sequential(storage, content):
    ids = [storage.add(content).id for _ in range(3)]
    assert ids == ["0001", "0002", "0003"]


def test_next_id_on_missing_folder(storage):
    assert not storage.root.exists()
    assert storage.next_id() == "0001"


def test_id_of_a_deleted_decision_is_not_reused_in_the_middle(storage, content):
    for _ in range(3):
        storage.add(content)
    next(storage.root.glob("0002-*.md")).unlink()
    assert storage.add(content).id == "0004"


# ---------- reading ----------

def test_round_trip_keeps_everything(storage, content):
    saved = storage.add(content)
    assert storage.get("0001") == saved


def test_round_trip_with_special_characters_and_paragraphs(storage, content):
    tricky = content.model_copy(
        update={
            "title": "Use Redis: for caching",
            "decision": "First paragraph.\n\nSecond paragraph with - a dash.",
        }
    )
    saved = storage.add(tricky)
    assert storage.get(saved.id) == saved


def test_get_missing_decision_lists_existing_ids(storage, content):
    storage.add(content)
    with pytest.raises(DecisionNotFoundError) as error:
        storage.get("0007")
    assert error.value.existing_ids == ["0001"]


def test_get_with_malicious_id_is_not_found(storage, content):
    storage.add(content)
    for bad_id in ["*", "../0001", "0001-use-jwt-for-auth", "1"]:
        with pytest.raises(DecisionNotFoundError):
            storage.get(bad_id)


def test_list_is_sorted_by_id(storage, content):
    for _ in range(3):
        storage.add(content)
    assert [d.id for d in storage.list_decisions()] == ["0001", "0002", "0003"]


def test_list_on_missing_folder_is_empty(storage):
    assert storage.list_decisions() == []


def test_other_files_in_folder_are_ignored(storage, content):
    storage.add(content)
    (storage.root / "README.md").write_text("notes", encoding="utf-8")
    (storage.root / "notes.txt").write_text("notes", encoding="utf-8")
    assert len(storage.list_decisions()) == 1


# ---------- updating ----------

def test_update_persists_changes_and_keeps_file_name(storage, content):
    decision = storage.add(content)
    names_before = sorted(p.name for p in storage.root.glob("*.md"))

    decision.status = DecisionStatus.SUPERSEDED
    decision.superseded_by = "0002"
    storage.update(decision)

    assert sorted(p.name for p in storage.root.glob("*.md")) == names_before
    loaded = storage.get("0001")
    assert loaded.status == DecisionStatus.SUPERSEDED
    assert loaded.superseded_by == "0002"


def test_update_missing_decision_raises(storage, content):
    decision = storage.add(content)
    decision.id = "0009"
    with pytest.raises(DecisionNotFoundError):
        storage.update(decision)


# ---------- file format ----------

def test_file_format_is_clean(storage, content):
    storage.add(content)
    raw = (storage.root / "0001-use-jwt-for-auth.md").read_bytes()
    text = raw.decode("utf-8")
    assert raw.startswith(b"---\n")
    assert b"\r" not in raw
    assert "id: '0001'" in text
    assert "## Reason" in text


def test_no_temporary_files_are_left_behind(storage, content):
    storage.add(content)
    assert not list(storage.root.glob("*.tmp"))


# ---------- damaged files ----------

def _only_file(storage):
    return next(storage.root.glob("0001-*.md"))


def test_file_without_front_matter_is_invalid(storage, content):
    storage.add(content)
    _only_file(storage).write_text("# Just a title", encoding="utf-8")
    with pytest.raises(InvalidDecisionFileError):
        storage.get("0001")


def test_broken_yaml_is_invalid(storage, content):
    storage.add(content)
    _only_file(storage).write_text(
        "---\nid: [unclosed\n---\n## Decision\nx\n", encoding="utf-8"
    )
    with pytest.raises(InvalidDecisionFileError):
        storage.get("0001")


def test_missing_section_is_invalid(storage, content):
    storage.add(content)
    path = _only_file(storage)
    path.write_text(path.read_text(encoding="utf-8").replace("## Reason", "## Why"), encoding="utf-8")
    with pytest.raises(InvalidDecisionFileError) as error:
        storage.get("0001")
    assert "reason" in str(error.value)


def test_id_must_match_file_name(storage, content):
    storage.add(content)
    path = _only_file(storage)
    path.rename(path.with_name("0002-use-jwt-for-auth.md"))
    with pytest.raises(InvalidDecisionFileError):
        storage.get("0002")


def test_hand_edited_hebrew_is_invalid(storage, content):
    storage.add(content)
    path = _only_file(storage)
    text = path.read_text(encoding="utf-8").replace(
        "Stateless scaling across servers.", "בגלל סקיילינג"
    )
    path.write_text(text, encoding="utf-8")
    with pytest.raises(InvalidDecisionFileError):
        storage.get("0001")

# ---------- skipping damaged files ----------

def test_load_all_with_healthy_files_has_no_problems(storage, content):
    for _ in range(2):
        storage.add(content)
    result = storage.load_all()
    assert [d.id for d in result.decisions] == ["0001", "0002"]
    assert result.problems == []


def test_load_all_skips_damaged_file_and_reports_it(storage, content):
    for _ in range(3):
        storage.add(content)
    next(storage.root.glob("0002-*.md")).write_text("garbage", encoding="utf-8")

    result = storage.load_all()

    assert [d.id for d in result.decisions] == ["0001", "0003"]
    assert len(result.problems) == 1
    assert "0002" in result.problems[0].path


def test_load_all_on_missing_folder_is_empty(storage):
    result = storage.load_all()
    assert result.decisions == []
    assert result.problems == []


def test_list_decisions_is_still_strict(storage, content):
    for _ in range(2):
        storage.add(content)
    next(storage.root.glob("0002-*.md")).write_text("garbage", encoding="utf-8")
    with pytest.raises(InvalidDecisionFileError):
        storage.list_decisions()


def test_damaged_file_still_reserves_its_id(storage, content):
    for _ in range(2):
        storage.add(content)
    next(storage.root.glob("0002-*.md")).write_text("garbage", encoding="utf-8")
    assert storage.add(content).id == "0003"