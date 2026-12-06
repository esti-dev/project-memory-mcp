"""Tests for project_memory.server (registration and descriptions of the tools)."""

import asyncio

import pytest

from project_memory.handlers import Handlers
from project_memory.server import build_server
from project_memory.service import DecisionService

EXPECTED_TOOLS = {
    "propose_decision",
    "confirm_decision",
    "cancel_decision",
    "search_decisions",
    "get_decisions_for_file",
    "check_conflict",
}


@pytest.fixture
def tools(storage, drafts, tmp_path):
    server = build_server(Handlers(DecisionService(storage, drafts), tmp_path))
    return asyncio.run(server.list_tools())


def test_all_tools_are_registered(tools):
    assert {tool.name for tool in tools} == EXPECTED_TOOLS


def test_tool_names_are_verb_noun(tools):
    assert all("_" in tool.name for tool in tools)


def test_every_description_has_the_four_parts(tools):
    for tool in tools:
        text = tool.description
        assert "Use when" in text, tool.name
        assert "Args:" in text, tool.name
        assert "Returns:" in text, tool.name
        assert len(text) > 100, tool.name