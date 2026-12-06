"""Finding decisions that a planned change might contradict.

This module does NOT decide whether there is a contradiction. It gathers the
evidence (related decisions, ranked) and the AI model draws the conclusion.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from project_memory.config import (
    DEFAULT_CONFLICT_LIMIT,
    FILE_MATCH_BONUS,
    REJECTED_MATCH_BONUS,
)
from project_memory.models import Decision, DecisionStatus
from project_memory.search import path_matches, score_decision, tokenize


@dataclass(frozen=True)
class ConflictCandidate:
    """A saved decision that may be affected by the planned change."""

    decision: Decision
    score: float
    reasons: list[str] = field(default_factory=list)
    matched_files: list[str] = field(default_factory=list)
    rejected_matches: list[str] = field(default_factory=list)


def _rejected_words(decision: Decision) -> dict[str, str]:
    """Words from the rejected alternatives, each mapped to the alternative it came from."""
    words: dict[str, str] = {}
    for alternative in decision.rejected_alternatives:
        for word in tokenize(alternative):
            words.setdefault(word, alternative)
    return words


def find_conflicts(
    decisions: Iterable[Decision],
    change: str,
    files: Iterable[str] = (),
    *,
    limit: int = DEFAULT_CONFLICT_LIMIT,
) -> list[ConflictCandidate]:
    """Active decisions related to a planned change, most related first."""
    change_words = list(dict.fromkeys(tokenize(change)))
    touched_files = [f for f in files if f and f.strip()]

    candidates: list[ConflictCandidate] = []
    for decision in decisions:
        if decision.status != DecisionStatus.ACTIVE:
            continue

        score, matched_parts = score_decision(decision, change_words) if change_words else (0.0, [])
        reasons: list[str] = []
        if matched_parts:
            reasons.append("words match: " + ", ".join(matched_parts))

        matched_files = [
            touched
            for touched in touched_files
            if any(path_matches(pattern, touched) for pattern in decision.affected_files)
        ]
        if matched_files:
            score += FILE_MATCH_BONUS
            reasons.append("covers a file this change touches")

        rejected = _rejected_words(decision)
        rejected_matches = sorted({rejected[w] for w in change_words if w in rejected})
        if rejected_matches:
            score += REJECTED_MATCH_BONUS
            reasons.append("the change mentions something this decision rejected")

        if score > 0:
            candidates.append(
                ConflictCandidate(decision, score, reasons, matched_files, rejected_matches)
            )

    candidates.sort(key=lambda c: (-c.score, -int(c.decision.id)))
    return candidates[: max(1, limit)]


def format_report(
    change: str,
    candidates: list[ConflictCandidate],
    warning: str | None = None,
) -> str:
    """Write the findings as plain text for the AI model to read."""
    lines: list[str] = []
    if warning:
        lines += [warning, ""]

    if not candidates:
        lines.append(f"No active decisions related to this change were found: {change}")
        return "\n".join(lines)

    lines += [
        f"Planned change: {change}",
        f"Found {len(candidates)} possibly related active decision(s), most related first.",
        "Review each one and tell the user if the change contradicts it.",
        "",
    ]
    for c in candidates:
        d = c.decision
        lines += [
            f"[{d.id}] {d.title}  (decided {d.created.isoformat()}, why shown: {'; '.join(c.reasons)})",
            f"  Decision: {d.decision}",
            f"  Reason: {d.reason}",
        ]
        if c.rejected_matches:
            lines.append("  RED FLAG - already rejected here: " + "; ".join(c.rejected_matches))
        elif d.rejected_alternatives:
            lines.append("  Rejected: " + "; ".join(d.rejected_alternatives))
        if c.matched_files:
            lines.append("  Touches: " + ", ".join(c.matched_files))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"