"""Shared test fixtures."""

from datetime import datetime, timedelta, timezone

import pytest

from project_memory.models import DecisionContent
from project_memory.storage import DecisionStorage, DraftStorage


class FakeClock:
    """A clock that tests can move forward, so we never wait for real time."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture
def storage(tmp_path):
    """A storage that works inside a temporary folder, deleted after each test."""
    return DecisionStorage(tmp_path / ".decisions")


@pytest.fixture
def content():
    """Valid decision content to use in tests."""
    return DecisionContent(
        title="Use JWT for auth",
        decision="Use JWT tokens instead of server sessions.",
        reason="Stateless scaling across servers.",
        rejected_alternatives=["Server-side sessions: need shared storage"],
        affected_files=["src/auth.py"],
        tags=["auth", "api"],
    )


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def drafts(tmp_path, clock):
    """A draft storage with a controllable clock."""
    return DraftStorage(tmp_path / ".decisions" / ".drafts", clock=clock)