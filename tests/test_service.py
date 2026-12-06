"""Tests for DecisionService."""

import pytest

from project_memory.config import Settings
from project_memory.errors import (
    DecisionNotFoundError,
    DraftNotFoundError,
    InvalidSupersedeError,
)
from project_memory.models import DecisionStatus
from project_memory.service import DecisionService


@pytest.fixture
def service(storage, drafts):
    return DecisionService(storage, drafts)


@pytest.fixture
def newer(content):
    return content.model_copy(update={"title": "Use sessions again"})


def _decision_files(storage):
    return sorted(p.name for p in storage.root.glob("0*.md")) if storage.root.exists() else []


# ---------- propose / confirm / cancel ----------

def test_propose_saves_only_a_draft(service, storage, drafts, content):
    draft = service.propose(content)
    assert _decision_files(storage) == []
    assert drafts.get(draft.draft_id) == draft


def test_confirm_creates_the_decision_and_removes_the_draft(service, storage, drafts, content):
    draft = service.propose(content)
    decision = service.confirm(draft.draft_id)
    assert decision.id == "0001"
    assert storage.get("0001") == decision
    with pytest.raises(DraftNotFoundError):
        drafts.get(draft.draft_id)


def test_confirming_twice_does_not_duplicate(service, storage, content):
    draft = service.propose(content)
    service.confirm(draft.draft_id)
    with pytest.raises(DraftNotFoundError):
        service.confirm(draft.draft_id)
    assert len(_decision_files(storage)) == 1


def test_cancel_removes_the_draft_and_saves_nothing(service, storage, drafts, content):
    draft = service.propose(content)
    service.cancel(draft.draft_id)
    assert _decision_files(storage) == []
    with pytest.raises(DraftNotFoundError):
        drafts.get(draft.draft_id)


def test_cancel_unknown_draft_raises(service):
    with pytest.raises(DraftNotFoundError):
        service.cancel("deadbeef")


def test_expired_draft_cannot_be_confirmed(service, clock, content):
    draft = service.propose(content)
    clock.advance(hours=25)
    with pytest.raises(DraftNotFoundError):
        service.confirm(draft.draft_id)


# ---------- superseding ----------

def test_propose_supersede_of_missing_decision_creates_no_draft(service, drafts, content):
    with pytest.raises(DecisionNotFoundError):
        service.propose(content, supersedes="0005")
    assert not drafts.folder.exists() or not list(drafts.folder.glob("*.json"))


def test_propose_supersede_of_inactive_decision_is_rejected(service, storage, content, newer):
    old = storage.add(content)
    storage.update(old.model_copy(update={"status": DecisionStatus.REVOKED}))
    with pytest.raises(InvalidSupersedeError):
        service.propose(newer, supersedes="0001")


def test_confirm_marks_the_old_decision_as_superseded(service, storage, content, newer):
    storage.add(content)
    draft = service.propose(newer, supersedes="0001")
    new = service.confirm(draft.draft_id)

    old = storage.get("0001")
    assert new.id == "0002"
    assert old.status == DecisionStatus.SUPERSEDED
    assert old.superseded_by == "0002"
    assert storage.get("0002").status == DecisionStatus.ACTIVE


def test_old_decision_changed_after_proposal_blocks_confirm(
    service, storage, drafts, content, newer
):
    old = storage.add(content)
    draft = service.propose(newer, supersedes="0001")
    storage.update(old.model_copy(update={"status": DecisionStatus.REVOKED}))

    with pytest.raises(InvalidSupersedeError):
        service.confirm(draft.draft_id)

    assert _decision_files(storage) == [p.name for p in storage.root.glob("0001-*.md")]
    assert drafts.get(draft.draft_id) == draft  # still there for the user to cancel


# ---------- failures ----------

def test_failure_while_marking_old_decision_undoes_everything(
    service, storage, drafts, content, newer, monkeypatch
):
    storage.add(content)
    draft = service.propose(newer, supersedes="0001")

    def broken_update(decision):
        raise OSError("disk problem")

    monkeypatch.setattr(storage, "update", broken_update)
    with pytest.raises(OSError):
        service.confirm(draft.draft_id)

    # Back to the original state: one active decision, and the draft still exists.
    assert len(_decision_files(storage)) == 1
    assert storage.get("0001").status == DecisionStatus.ACTIVE
    assert drafts.get(draft.draft_id) == draft

    # And trying again after the problem is gone works.
    monkeypatch.undo()
    assert service.confirm(draft.draft_id).id == "0002"
    assert storage.get("0001").status == DecisionStatus.SUPERSEDED


def test_failure_deleting_the_draft_does_not_fail_the_confirmation(
    service, storage, drafts, content, monkeypatch
):
    draft = service.propose(content)

    def broken_delete(draft_id):
        raise OSError("cannot delete")

    monkeypatch.setattr(drafts, "delete", broken_delete)
    decision = service.confirm(draft.draft_id)
    assert storage.get(decision.id) == decision


# ---------- building from settings ----------

def test_service_can_be_built_from_settings(tmp_path, content):
    settings = Settings(decisions_dir=tmp_path / ".decisions")
    service = DecisionService.from_settings(settings)
    draft = service.propose(content)
    assert service.confirm(draft.draft_id).id == "0001"