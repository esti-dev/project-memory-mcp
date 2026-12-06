"""Reading and writing decision files on disk.

This is the only module that touches the file system for decisions.
"""

from __future__ import annotations

import os
import re
import secrets
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from pydantic import ValidationError

from project_memory.config import DEFAULT_DRAFT_TTL, MAX_SLUG_LENGTH
from project_memory.errors import (
    DecisionNotFoundError,
    DraftNotFoundError,
    InvalidDecisionFileError,
    NotEnglishError,
)
from project_memory.models import Decision, DecisionContent, Draft

FRONT_MATTER_MARK = "---"
FILE_NAME_PATTERN = re.compile(r"^(\d{4})-.+\.md$")
ID_PATTERN = re.compile(r"^\d{4}$")
DRAFT_ID_PATTERN = re.compile(r"^[0-9a-f]{8}$")

SECTION_HEADINGS = {
    "## Decision": "decision",
    "## Reason": "reason",
    "## Rejected alternatives": "alternatives",
}


# ---------- file names ----------

def slugify(title: str) -> str:
    """Turn a title into a safe file-name part: 'Use JWT!' -> 'use-jwt'."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    slug = slug[:MAX_SLUG_LENGTH].strip("-")
    return slug or "decision"


# ---------- text <-> Decision ----------

def render_decision(decision: Decision) -> str:
    """Convert a Decision into the text of its file."""
    meta = {
        "id": decision.id,
        "title": decision.title,
        "status": decision.status.value,
        "created": decision.created,
        "superseded_by": decision.superseded_by,
        "tags": decision.tags,
        "affected_files": decision.affected_files,
    }
    front_matter = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip()

    lines = [
        FRONT_MATTER_MARK,
        front_matter,
        FRONT_MATTER_MARK,
        "",
        f"# {decision.title}",
        "",
        "## Decision",
        "",
        decision.decision,
        "",
        "## Reason",
        "",
        decision.reason,
        "",
    ]
    if decision.rejected_alternatives:
        lines += ["## Rejected alternatives", ""]
        lines += [f"- {' '.join(item.split())}" for item in decision.rejected_alternatives]
        lines.append("")
    return "\n".join(lines)


def _split_sections(lines: list[str]) -> dict[str, str]:
    """Group the Markdown body into named sections by their '## ' headings."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines:
        name = SECTION_HEADINGS.get(line.strip())
        if name is not None:
            current = name
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    return {name: "\n".join(body).strip() for name, body in sections.items()}


def parse_decision(text: str, path: str) -> Decision:
    """Convert the text of a decision file back into a Decision."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != FRONT_MATTER_MARK:
        raise InvalidDecisionFileError(path, "the file must start with a '---' line")

    end = next(
        (i for i in range(1, len(lines)) if lines[i].strip() == FRONT_MATTER_MARK), None
    )
    if end is None:
        raise InvalidDecisionFileError(path, "the front matter is not closed with '---'")

    try:
        meta = yaml.safe_load("\n".join(lines[1:end]))
    except yaml.YAMLError as exc:
        raise InvalidDecisionFileError(path, f"the front matter is not valid YAML ({exc})") from exc
    if not isinstance(meta, dict):
        raise InvalidDecisionFileError(path, "the front matter must be a list of 'key: value' lines")

    sections = _split_sections(lines[end + 1 :])
    missing = [name for name in ("decision", "reason") if not sections.get(name)]
    if missing:
        raise InvalidDecisionFileError(path, f"missing section(s): {', '.join(missing)}")

    alternatives = [
        line[2:].strip()
        for line in sections.get("alternatives", "").splitlines()
        if line.startswith("- ")
    ]

    data = {
        **meta,
        "decision": sections["decision"],
        "reason": sections["reason"],
        "rejected_alternatives": alternatives,
    }
    try:
        return Decision(**data)
    except (ValidationError, NotEnglishError) as exc:
        raise InvalidDecisionFileError(path, str(exc)) from exc


# ---------- safe writing ----------

def atomic_write(path: Path, text: str) -> None:
    """Write a file so that a crash can never leave it half-written.

    The text goes to a temporary file first, which then replaces the real file
    in one step.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=".write-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise

@dataclass
class LoadResult:
    """The outcome of loading every decision: the good ones, and the problems found."""

    decisions: list[Decision] = field(default_factory=list)
    problems: list[InvalidDecisionFileError] = field(default_factory=list)

# ---------- the storage ----------

class DecisionStorage:
    """Stores decisions as Markdown files inside one folder."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    # -- helpers --

    def _decision_files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return sorted(p for p in self.root.iterdir() if FILE_NAME_PATTERN.match(p.name))

    def _find_path(self, decision_id: str) -> Path | None:
        if not ID_PATTERN.match(decision_id):
            return None
        prefix = f"{decision_id}-"
        return next((p for p in self._decision_files() if p.name.startswith(prefix)), None)

    def existing_ids(self) -> list[str]:
        return [p.name[:4] for p in self._decision_files()]

    def next_id(self) -> str:
        """The next free ID. Based on file names, so even a damaged file keeps its number."""
        ids = [int(i) for i in self.existing_ids()]
        return f"{(max(ids) + 1) if ids else 1:04d}"

    def _read(self, path: Path) -> Decision:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise InvalidDecisionFileError(str(path), f"the file cannot be read ({exc})") from exc
        decision = parse_decision(text, str(path))
        if decision.id != path.name[:4]:
            raise InvalidDecisionFileError(
                str(path),
                f"the id inside the file ({decision.id}) does not match the file name ({path.name[:4]})",
            )
        return decision

    # -- public API --

    def add(self, content: DecisionContent) -> Decision:
        """Save new content as a new decision with the next free ID."""
        decision = Decision(id=self.next_id(), **content.model_dump())
        path = self.root / f"{decision.id}-{slugify(decision.title)}.md"
        atomic_write(path, render_decision(decision))
        return decision

    def get(self, decision_id: str) -> Decision:
        path = self._find_path(decision_id)
        if path is None:
            raise DecisionNotFoundError(decision_id, self.existing_ids())
        return self._read(path)

    def list_decisions(self) -> list[Decision]:
        return [self._read(path) for path in self._decision_files()]

    def load_all(self) -> LoadResult:
        """Load every decision, skipping damaged files instead of failing.

        Damaged files are not hidden: each one is reported in `problems`.
        """
        result = LoadResult()
        for path in self._decision_files():
            try:
                result.decisions.append(self._read(path))
            except InvalidDecisionFileError as exc:
                result.problems.append(exc)
        return result

    def update(self, decision: Decision) -> None:
        """Rewrite an existing decision (for example after changing its status)."""
        path = self._find_path(decision.id)
        if path is None:
            raise DecisionNotFoundError(decision.id, self.existing_ids())
        atomic_write(path, render_decision(decision))

    def discard(self, decision_id: str) -> None:
        """Delete a decision file. Used only to undo a half-finished confirmation."""
        path = self._find_path(decision_id)
        if path is not None:
            path.unlink(missing_ok=True)

# ---------- drafts ----------

def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DraftStorage:
    """Stores proposed decisions that are waiting for the user's approval."""

    def __init__(
        self,
        folder: Path,
        ttl: timedelta = DEFAULT_DRAFT_TTL,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.folder = Path(folder)
        self.ttl = ttl
        self.clock = clock

    # -- helpers --

    def _path(self, draft_id: str) -> Path | None:
        if not DRAFT_ID_PATTERN.match(draft_id):
            return None
        return self.folder / f"{draft_id}.json"

    def _is_expired(self, draft: Draft) -> bool:
        return self.clock() - draft.created_at > self.ttl

    def _load(self, path: Path) -> Draft | None:
        """Read a draft file. Returns None if the file is damaged."""
        try:
            draft = Draft.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValidationError, NotEnglishError, OSError, UnicodeDecodeError):
            return None
        if draft.draft_id != path.stem:
            return None
        return draft

    def _new_id(self) -> str:
        while True:
            candidate = secrets.token_hex(4)
            if not (self.folder / f"{candidate}.json").exists():
                return candidate

    # -- public API --

    def create(self, content: DecisionContent, supersedes: str | None = None) -> Draft:
        """Save a new draft and return it. Old drafts are cleaned up first."""
        self.purge_expired()
        draft = Draft(
            draft_id=self._new_id(),
            content=content,
            supersedes=supersedes,
            created_at=self.clock(),
        )
        atomic_write(self.folder / f"{draft.draft_id}.json", draft.model_dump_json(indent=2))
        return draft

    def get(self, draft_id: str) -> Draft:
        path = self._path(draft_id)
        if path is None or not path.is_file():
            raise DraftNotFoundError(draft_id)
        draft = self._load(path)
        if draft is None or self._is_expired(draft):
            path.unlink(missing_ok=True)
            raise DraftNotFoundError(draft_id)
        return draft

    def delete(self, draft_id: str) -> None:
        """Remove a draft (after confirming or cancelling it). Safe to call twice."""
        path = self._path(draft_id)
        if path is not None:
            path.unlink(missing_ok=True)

    def purge_expired(self) -> int:
        """Delete expired and damaged drafts. Returns how many were removed."""
        if not self.folder.is_dir():
            return 0
        removed = 0
        for path in self.folder.glob("*.json"):
            draft = self._load(path)
            if draft is None or self._is_expired(draft):
                path.unlink(missing_ok=True)
                removed += 1
        return removed

