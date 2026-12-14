"""The logic behind each tool, written as plain functions.

server.py only registers these with MCP. Keeping them separate means they can
be tested without running a server.

Every tool answers with one of two shapes:
    {"ok": True,  "result": "..."}
    {"ok": False, "error": {"code": "...", "message": "...", "hint": "..."}}
"""

from __future__ import annotations

import functools
import logging
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from project_memory.config import (
        DEFAULT_TIMEOUT_SECONDS,
        MAX_LIMIT,
        MAX_OUTPUT_CHARS,
        MAX_QUERY_LENGTH,
)
from project_memory.conflicts import find_conflicts, format_report
from project_memory.errors import ProjectMemoryError
from project_memory.models import Decision, DecisionContent
from project_memory.search import decisions_for_file, search, warning_for
from project_memory.service import DecisionService
from project_memory.timeout import run_with_timeout

logger = logging.getLogger("project_memory")

Response = dict[str, Any]

# ---------- answer shapes ----------

def success(result: str) -> Response:
    return {"ok": True, "result": result}


def failure(code: str, message: str, hint: str) -> Response:
    return {"ok": False, "error": {"code": code, "message": message, "hint": hint}}


def error_response(exc: Exception) -> Response:
    """Turn ANY error into a structured answer. Never raises."""
    if isinstance(exc, ValidationError):
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in exc.errors()
        )
        return failure(
            "INVALID_INPUT",
            f"The input is not valid. {problems}",
            "Fix the fields named in the message and call the tool again.",
        )
    if isinstance(exc, ValueError):
        return failure(
            "INVALID_INPUT",
            str(exc),
            "Fix the input described in the message and call the tool again.",
        )
    if isinstance(exc, ProjectMemoryError):
        return failure(exc.code, str(exc), exc.hint)

    # A real bug. The details go to the log (stderr), not to the AI model.
    logger.error("Unexpected error in a tool", exc_info=exc)
    return failure(
        "INTERNAL_ERROR",
        "An unexpected error occurred inside the server.",
        "This is a bug, not a mistake in your input. Tell the user; the details are in the server log.",
    )


def guarded(method):
    """Run a handler: a returned string becomes a success, any error becomes a failure."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs) -> Response:
        try:
            text = run_with_timeout(lambda: method(self, *args, **kwargs), self.timeout)
            return success(cap_text(text))
        except Exception as exc:  # noqa: BLE001 - this is the one place that must catch everything
            return error_response(exc)

    return wrapper


# ---------- size limits ----------

def clamp_limit(limit: int) -> int:
    """Keep a requested number of results inside 1..MAX_LIMIT."""
    return max(1, min(limit, MAX_LIMIT))


def cap_text(text: str) -> str:
    """Cut an answer that is too long, and say so."""
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    cut = text[:MAX_OUTPUT_CHARS].rsplit("\n\n", 1)[0]  # cut between decisions, not mid-sentence
    return (
        f"{cut}\n\n[TRUNCATED: the answer was too long. "
        "Narrow it with a more specific query, tags, or a smaller limit.]"
    )


def _short(text: str, name: str) -> str:
    if len(text) > MAX_QUERY_LENGTH:
        raise ValueError(f"{name} is too long (max {MAX_QUERY_LENGTH} characters)")
    return text


# ---------- text helpers ----------

def _bullets(items: list[str]) -> str:
    return "\n".join(f"  - {item}" for item in items) if items else "  (none)"


def describe_decision(d: Decision) -> str:
    """A readable block of text for one decision."""
    lines = [
        f"[{d.id}] {d.title}  (status: {d.status.value}, decided {d.created.isoformat()})",
        f"  Decision: {d.decision}",
        f"  Reason: {d.reason}",
    ]
    if d.rejected_alternatives:
        lines.append("  Rejected alternatives:\n" + _bullets(d.rejected_alternatives))
    if d.affected_files:
        lines.append("  Affected files: " + ", ".join(d.affected_files))
    if d.tags:
        lines.append("  Tags: " + ", ".join(d.tags))
    if d.superseded_by:
        lines.append(f"  Replaced by: {d.superseded_by}")
    return "\n".join(lines)


def to_project_path(file_path: str, project_root: Path) -> str:
    """Turn an absolute path into one relative to the project root, if it is inside it."""
    candidate = Path(file_path)
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(project_root.resolve()).as_posix()
        except ValueError:
            return file_path
    return file_path


# ---------- the tools ----------

class Handlers:
    def __init__(
        self,
        service: DecisionService,
        project_root: Path,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.service = service
        self.project_root = project_root
        self.timeout = timeout

    def _load(self):
        result = self.service.decisions.load_all()
        return result.decisions, warning_for(result.problems)

    @staticmethod
    def _with_warning(text: str, warning: str | None) -> str:
        return f"{warning}\n\n{text}" if warning else text

    @guarded
    def propose(
        self,
        title: str,
        decision: str,
        reason: str,
        rejected_alternatives: list[str] | None = None,
        affected_files: list[str] | None = None,
        tags: list[str] | None = None,
        supersedes: str | None = None,
    ) -> str:
        content = DecisionContent(
            title=title,
            decision=decision,
            reason=reason,
            rejected_alternatives=rejected_alternatives or [],
            affected_files=[to_project_path(f, self.project_root) for f in affected_files or []],
            tags=tags or [],
        )
        draft = self.service.propose(content, supersedes)

        c = draft.content
        replaces = f"\nThis would REPLACE decision {draft.supersedes}." if draft.supersedes else ""
        return (
            f"Draft {draft.draft_id} created. NOTHING IS SAVED YET.{replaces}\n\n"
            f"Title: {c.title}\nDecision: {c.decision}\nReason: {c.reason}\n"
            f"Rejected alternatives:\n{_bullets(c.rejected_alternatives)}\n"
            f"Affected files: {', '.join(c.affected_files) or '(none)'}\n"
            f"Tags: {', '.join(c.tags) or '(none)'}\n\n"
            "NEXT STEP: show the user this draft in BOTH their own language and English, "
            "side by side, and ask for approval. Call confirm_decision only after the user "
            "explicitly approves. If they want changes, call propose_decision again; "
            f"call cancel_decision with draft_id '{draft.draft_id}' to drop this one."
        )

    @guarded
    def confirm(self, draft_id: str) -> str:
        decision = self.service.confirm(draft_id)
        return "Saved.\n\n" + describe_decision(decision)

    @guarded
    def cancel(self, draft_id: str) -> str:
        self.service.cancel(draft_id)
        return f"Draft {draft_id} was discarded. Nothing was saved."

    @guarded
    def search(
        self,
        query: str = "",
        tags: list[str] | None = None,
        include_inactive: bool = False,
        limit: int = 10,
    ) -> str:
        _short(query, "query")
        decisions, warning = self._load()
        hits = search(
            decisions,
            query,
            tags=tags,
            include_inactive=include_inactive,
            limit=clamp_limit(limit),
        )
        if not hits:
            return self._with_warning("No matching decisions were found.", warning)
        body = "\n\n".join(describe_decision(h.decision) for h in hits)
        return self._with_warning(f"Found {len(hits)} decision(s), best match first:\n\n{body}", warning)

    @guarded
    def for_file(self, file_path: str, include_inactive: bool = False) -> str:
        decisions, warning = self._load()
        relative = to_project_path(file_path, self.project_root)
        found = decisions_for_file(decisions, relative, include_inactive=include_inactive)
        found = found[:MAX_LIMIT]
        if not found:
            return self._with_warning(f"No decisions affect {relative}.", warning)
        body = "\n\n".join(describe_decision(d) for d in found)
        return self._with_warning(f"{len(found)} decision(s) affect {relative}:\n\n{body}", warning)

    @guarded
    def check_conflict(self, change: str, files: list[str] | None = None) -> str:
        _short(change, "change")
        decisions, warning = self._load()
        relative = [to_project_path(f, self.project_root) for f in files or []]
        candidates = find_conflicts(decisions, change, relative)
        return format_report(change, candidates, warning)