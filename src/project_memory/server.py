"""The MCP server: registers the tools and starts listening."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from project_memory.config import load_settings
from project_memory.handlers import Handlers
from project_memory.service import DecisionService


def build_server(handlers: Handlers) -> FastMCP:
    mcp = FastMCP("project-memory")

    @mcp.tool()
    def propose_decision(
        title: str,
        decision: str,
        reason: str,
        rejected_alternatives: list[str] | None = None,
        affected_files: list[str] | None = None,
        tags: list[str] | None = None,
        supersedes: str | None = None,
    ) -> dict[str, Any]:
        """Propose saving a project decision. Creates a DRAFT only; nothing is saved.

        Use when: you and the user reached a meaningful decision (architecture, library
        choice, a team rule, or a direction that was rejected). Not for small details.
        ALL TEXT MUST BE IN ENGLISH: if the conversation is in another language,
        translate first, then show the user the draft in their language AND in English
        and wait for approval before calling confirm_decision.

        Args:
            title: Short name of the decision, 3-120 characters.
            decision: What was decided (up to 2000 characters).
            reason: Why it was decided (up to 2000 characters).
            rejected_alternatives: Options that were considered and rejected, with the reason (max 20).
            affected_files: Paths relative to the project root; a folder covers all files in it (max 20).
            tags: Short topic labels such as "auth" or "database" (max 20).
            supersedes: 4-digit ID of an active decision this one replaces, e.g. "0003".

        Returns:
            {"ok": true, "result": text with the draft and its draft_id}, or
            {"ok": false, "error": {"code", "message", "hint"}}.
        """
        return handlers.propose(
            title, decision, reason, rejected_alternatives, affected_files, tags, supersedes
        )

    @mcp.tool()
    def confirm_decision(draft_id: str) -> dict[str, Any]:
        """Save a draft as a real decision.

        Use when: the user has seen the draft and EXPLICITLY approved it in this
        conversation. Never call it on your own initiative.

        Args:
            draft_id: The 8-character ID returned by propose_decision.

        Returns:
            {"ok": true, "result": "Saved." followed by the saved decision with its 4-digit ID}, or
            {"ok": false, "error": {...}} (for example DRAFT_NOT_FOUND if it expired or was
            already confirmed).
        """
        return handlers.confirm(draft_id)

    @mcp.tool()
    def cancel_decision(draft_id: str) -> dict[str, Any]:
        """Discard a draft without saving anything.

        Use when: the user rejects the draft, or asks for changes (then call
        propose_decision again with the corrected text).

        Args:
            draft_id: The 8-character ID returned by propose_decision.

        Returns:
            {"ok": true, "result": confirmation that the draft was discarded}, or
            {"ok": false, "error": {...}} if the draft does not exist.
        """
        return handlers.cancel(draft_id)

    @mcp.tool()
    def search_decisions(
        query: str = "",
        tags: list[str] | None = None,
        include_inactive: bool = False,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Search the project's saved decisions, best match first.

        Use when: starting work on a topic, to learn what was already decided and why.
        Decisions are stored in English, so translate the query to English first and try
        a couple of phrasings (e.g. "auth", then "login"), because matching is by words.
        An empty query lists the newest decisions.

        Args:
            query: Words to look for (up to 500 characters).
            tags: Only decisions that have ALL of these tags.
            include_inactive: Also return replaced or revoked decisions. Default false.
            limit: Maximum results, 1-50 (larger values are reduced to 50). Default 10.

        Returns:
            {"ok": true, "result": text listing matching decisions with ID, status, reason}, or
            {"ok": false, "error": {...}}. A warning is added if some decision files were damaged.
        """
        return handlers.search(query, tags, include_inactive, limit)

    @mcp.tool()
    def get_decisions_for_file(file_path: str, include_inactive: bool = False) -> dict[str, Any]:
        """List the decisions that affect a file.

        Use when: BEFORE editing a file, to check for rules or past decisions about it.
        A folder named in a decision covers every file inside it.

        Args:
            file_path: Path relative to the project root (or an absolute path inside it).
            include_inactive: Also return replaced or revoked decisions. Default false.

        Returns:
            {"ok": true, "result": text listing the decisions (up to 50), newest first, or a
            statement that none affect the file}, or {"ok": false, "error": {...}}.
        """
        return handlers.for_file(file_path, include_inactive)

    @mcp.tool()
    def check_conflict(change: str, files: list[str] | None = None) -> dict[str, Any]:
        """Check whether a planned change might contradict a past decision.

        Use when: BEFORE a significant change (switching a library, changing architecture,
        reversing an approach). This tool gathers evidence; YOU judge whether there is a
        real conflict and tell the user. Anything marked RED FLAG was explicitly rejected
        earlier, so mention it clearly.

        Args:
            change: Description of the planned change, in English (up to 500 characters).
            files: Project-relative paths the change will touch.

        Returns:
            {"ok": true, "result": a report of related active decisions with their reasons}, or
            {"ok": false, "error": {...}}.
        """
        return handlers.check_conflict(change, files)

    return mcp


def create_server() -> FastMCP:
    settings = load_settings()
    service = DecisionService.from_settings(settings)
    return build_server(
        Handlers(service, settings.decisions_dir.parent, settings.operation_timeout)
    )