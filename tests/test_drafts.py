"""Tests for DraftStorage."""

import re

import pytest

from project_memory.errors import DraftNotFoundError
from project_memory.storage import DecisionStorage, DraftStorage


def _file_of(drafts, draft):
    return drafts.folder / f"{draft.draft_id}.json"


# ---------- creating and reading ----------

def test_create_saves_file_with_random_id(drafts, content):
    draft = drafts.create(content)
    assert re.fullmatch(r"[0-9a-f]{8}", draft.draft_id)
    assert _file_of(drafts, draft).is_file()


def test_drafts_are_invisible_to_decision_storage(tmp_path, content):
    root = tmp_path / ".decisions"
    storage = DecisionStorage(root)
    DraftStorage(root / ".drafts").create(content)
    assert storage.load_all().decisions == []
    assert storage.next_id() == "0001"


def test_round_trip_keeps_everything(drafts, content):
    draft = drafts.create(content)
    assert drafts.get(draft.draft_id) == draft


def test_supersedes_is_kept(drafts, content):
    draft = drafts.create(content, supersedes="0003")
    assert drafts.get(draft.draft_id).supersedes == "0003"


def test_two_drafts_get_different_ids(drafts, content):
    assert drafts.create(content).draft_id != drafts.create(content).draft_id


def test_no_temporary_files_are_left_behind(drafts, content):
    drafts.create(content)
    assert not list(drafts.folder.glob("*.tmp"))


# ---------- missing and unsafe ids ----------

def test_get_missing_draft_raises(drafts):
    with pytest.raises(DraftNotFoundError):
        drafts.get("deadbeef")


def test_get_with_unsafe_id_raises(drafts, content):
    drafts.create(content)
    for bad_id in ["*", "../x", "ABCDEF12", "abc", "", "0123456789"]:
        with pytest.raises(DraftNotFoundError):
            drafts.get(bad_id)


# ---------- expiry ----------

def test_draft_is_valid_before_expiry(drafts, clock, content):
    draft = drafts.create(content)
    clock.advance(hours=23)
    assert drafts.get(draft.draft_id) == draft


def test_expired_draft_is_not_found_and_deleted(drafts, clock, content):
    draft = drafts.create(content)
    clock.advance(hours=25)
    with pytest.raises(DraftNotFoundError):
        drafts.get(draft.draft_id)
    assert not _file_of(drafts, draft).exists()


def test_purge_removes_only_expired(drafts, clock, content):
    old = drafts.create(content)
    clock.advance(hours=20)
    fresh = drafts.create(content)
    clock.advance(hours=5)
    assert drafts.purge_expired() == 1
    assert not _file_of(drafts, old).exists()
    assert drafts.get(fresh.draft_id) == fresh


def test_create_purges_expired_automatically(drafts, clock, content):
    old = drafts.create(content)
    clock.advance(hours=25)
    drafts.create(content)
    assert not _file_of(drafts, old).exists()


def test_purge_on_missing_folder_returns_zero(drafts):
    assert not drafts.folder.exists()
    assert drafts.purge_expired() == 0


# ---------- deleting ----------

def test_delete_removes_the_draft(drafts, content):
    draft = drafts.create(content)
    drafts.delete(draft.draft_id)
    with pytest.raises(DraftNotFoundError):
        drafts.get(draft.draft_id)


def test_delete_is_safe_to_repeat_and_ignores_bad_ids(drafts, content):
    draft = drafts.create(content)
    drafts.delete(draft.draft_id)
    drafts.delete(draft.draft_id)
    drafts.delete("../../x")


# ---------- damaged drafts ----------

def test_damaged_draft_is_treated_as_not_found_and_removed(drafts, content):
    draft = drafts.create(content)
    path = _file_of(drafts, draft)
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(DraftNotFoundError):
        drafts.get(draft.draft_id)
    assert not path.exists()


def test_draft_whose_id_does_not_match_its_file_name_is_not_found(drafts, content):
    draft = drafts.create(content)
    path = _file_of(drafts, draft)
    path.rename(path.with_name("aaaaaaaa.json"))
    with pytest.raises(DraftNotFoundError):
        drafts.get("aaaaaaaa")