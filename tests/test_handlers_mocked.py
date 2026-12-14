"""Tests for Handlers with the whole service replaced by a Mock (no disk at all)."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from project_memory.errors import DraftNotFoundError
from project_memory.handlers import Handlers
from project_memory.models import Decision, DecisionContent, Draft
from project_memory.storage import LoadResult


@pytest.fixture
def service():
    return Mock()


@pytest.fixture
def handlers(service):
    return Handlers(service, Path("/project"))


def a_decision(decision_id="0001", **extra):
    return Decision(
        id=decision_id,
        title="Use JWT for auth",
        decision="Use JWT tokens instead of server sessions.",
        reason="Stateless scaling across servers.",
        **extra,
    )


def test_propose_passes_validated_content_to_the_service(handlers, service):
    content = DecisionContent(
        title="Use JWT for auth",
        decision="Use JWT tokens.",
        reason="Stateless scaling.",
    )
    service.propose.return_value = Draft(draft_id="abcd1234", content=content)

    response = handlers.propose("Use JWT for auth", "Use JWT tokens.", "Stateless scaling.")

    assert response["ok"] is True
    assert "abcd1234" in response["result"]
    service.propose.assert_called_once()
    sent_content, sent_supersedes = service.propose.call_args.args
    assert sent_content.title == "Use JWT for auth"
    assert sent_supersedes is None


def test_invalid_input_never_reaches_the_service(handlers, service):
    response = handlers.propose("ab", "Use JWT tokens.", "Stateless scaling.")

    assert response["error"]["code"] == "INVALID_INPUT"
    service.propose.assert_not_called()


def test_confirm_uses_the_draft_id_it_was_given(handlers, service):
    service.confirm.return_value = a_decision()

    response = handlers.confirm("abcd1234")

    service.confirm.assert_called_once_with("abcd1234")
    assert response["result"].startswith("Saved.")


def test_service_error_becomes_a_structured_error(handlers, service):
    service.confirm.side_effect = DraftNotFoundError("abcd1234")

    error = handlers.confirm("abcd1234")["error"]

    assert error["code"] == "DRAFT_NOT_FOUND"


def test_unexpected_service_error_is_hidden(handlers, service):
    service.cancel.side_effect = RuntimeError("secret detail")

    error = handlers.cancel("abcd1234")["error"]

    assert error["code"] == "INTERNAL_ERROR"
    assert "secret detail" not in str(error)


def test_search_reads_decisions_from_the_mocked_storage(handlers, service):
    service.decisions.load_all.return_value = LoadResult(decisions=[a_decision()])

    response = handlers.search("jwt")

    assert "[0001]" in response["result"]
    service.decisions.load_all.assert_called_once()


def test_search_shows_the_warning_from_the_storage_result(handlers, service):
    from project_memory.errors import InvalidDecisionFileError

    service.decisions.load_all.return_value = LoadResult(
        decisions=[a_decision()],
        problems=[InvalidDecisionFileError("x/0002-bad.md", "broken")],
    )

    assert handlers.search("jwt")["result"].startswith("Warning:")