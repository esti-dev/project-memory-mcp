"""Tests for project_memory.config."""

from datetime import timedelta

import pytest

from project_memory.config import (
    DEFAULT_DRAFT_TTL,
    find_decisions_dir,
    load_settings,
)
from project_memory.errors import InvalidConfigError


def test_env_variable_overrides_everything(tmp_path):
    target = tmp_path / "custom"
    env = {"PROJECT_MEMORY_DIR": str(target)}
    assert find_decisions_dir(start=tmp_path, env=env) == target.resolve()


def test_finds_existing_decisions_folder_in_a_parent(tmp_path):
    (tmp_path / ".decisions").mkdir()
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    assert find_decisions_dir(start=nested, env={}) == tmp_path.resolve() / ".decisions"


def test_uses_git_root_when_there_is_no_decisions_folder(tmp_path):
    (tmp_path / ".git").mkdir()
    nested = tmp_path / "src" / "pkg"
    nested.mkdir(parents=True)
    assert find_decisions_dir(start=nested, env={}) == tmp_path.resolve() / ".decisions"


def test_falls_back_to_the_starting_folder(tmp_path):
    start = tmp_path / "plain"
    start.mkdir()
    assert find_decisions_dir(start=start, env={}) == start.resolve() / ".decisions"


def test_default_ttl(tmp_path):
    assert load_settings(start=tmp_path, env={}).draft_ttl == DEFAULT_DRAFT_TTL


def test_ttl_from_environment(tmp_path):
    settings = load_settings(start=tmp_path, env={"PROJECT_MEMORY_DRAFT_TTL_HOURS": "48"})
    assert settings.draft_ttl == timedelta(hours=48)


@pytest.mark.parametrize("bad_value", ["abc", "0", "-5"])
def test_invalid_ttl_is_rejected(tmp_path, bad_value):
    with pytest.raises(InvalidConfigError):
        load_settings(start=tmp_path, env={"PROJECT_MEMORY_DRAFT_TTL_HOURS": bad_value})


def test_drafts_folder_is_inside_decisions_folder(tmp_path):
    settings = load_settings(start=tmp_path, env={"PROJECT_MEMORY_DIR": str(tmp_path / "d")})
    assert settings.drafts_dir == settings.decisions_dir / ".drafts"

def test_default_timeout(tmp_path):
    assert load_settings(start=tmp_path, env={}).operation_timeout == 10.0


def test_timeout_from_environment(tmp_path):
    settings = load_settings(start=tmp_path, env={"PROJECT_MEMORY_TIMEOUT_SECONDS": "3"})
    assert settings.operation_timeout == 3.0


@pytest.mark.parametrize("bad_value", ["abc", "0", "-1"])
def test_invalid_timeout_is_rejected(tmp_path, bad_value):
    with pytest.raises(InvalidConfigError):
        load_settings(start=tmp_path, env={"PROJECT_MEMORY_TIMEOUT_SECONDS": bad_value})