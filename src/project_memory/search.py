"""Searching saved decisions.

Pure functions: they receive a list of decisions and return results.
They never touch the disk.
"""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from project_memory.config import (
    DEFAULT_SEARCH_LIMIT,
    PREFIX_MATCH_FACTOR,
    PREFIX_MIN_LENGTH,
    SEARCH_STOPWORDS,
    SEARCH_WEIGHTS,
)
from project_memory.errors import InvalidDecisionFileError
from project_memory.models import Decision, DecisionStatus

_WORD = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class SearchHit:
    """One search result: the decision, its score, and where the words were found."""

    decision: Decision
    score: float
    matched: list[str] = field(default_factory=list)


# ---------- words ----------

def tokenize(text: str) -> list[str]:
    """Split text into lowercase words, dropping punctuation and very common words.

    "Use JWT for the auth.py file" -> ["use", "jwt", "auth", "py", "file"]
    """
    return [word for word in _WORD.findall(text.lower()) if word not in SEARCH_STOPWORDS]


def _field_words(decision: Decision) -> dict[str, list[str]]:
    """The words of each searchable part of a decision."""
    return {
        "title": tokenize(decision.title),
        "tags": [w for tag in decision.tags for w in tokenize(tag)],
        "files": [w for path in decision.affected_files for w in tokenize(path)],
        "decision": tokenize(decision.decision),
        "reason": tokenize(decision.reason),
        "alternatives": [w for a in decision.rejected_alternatives for w in tokenize(a)],
    }


def _token_score(query_word: str, words: list[str]) -> float:
    """1.0 for an exact match, a fraction for a prefix match, 0 for none."""
    best = 0.0
    for word in words:
        if word == query_word:
            return 1.0
        if len(query_word) >= PREFIX_MIN_LENGTH and word.startswith(query_word):
            best = PREFIX_MATCH_FACTOR
    return best


def score_decision(decision: Decision, query_words: list[str]) -> tuple[float, list[str]]:
    """Total score of a decision, and the names of the parts that matched."""
    total = 0.0
    matched: list[str] = []
    for name, words in _field_words(decision).items():
        points = sum(_token_score(q, words) for q in query_words)
        if points > 0:
            total += SEARCH_WEIGHTS[name] * points
            matched.append(name)
    return total, matched


# ---------- searching ----------

def search(
    decisions: Iterable[Decision],
    query: str = "",
    *,
    tags: Iterable[str] | None = None,
    include_inactive: bool = False,
    limit: int = DEFAULT_SEARCH_LIMIT,
) -> list[SearchHit]:
    """Find decisions, best match first.

    - Only active decisions, unless `include_inactive` is True.
    - If `tags` are given, a decision must have ALL of them.
    - An empty query returns the newest decisions (after the filters).
    """
    wanted_tags = {tag.strip().lower() for tag in (tags or []) if tag.strip()}
    query_words = list(dict.fromkeys(tokenize(query)))  # no repeats, order kept

    hits: list[SearchHit] = []
    for decision in decisions:
        if not include_inactive and decision.status != DecisionStatus.ACTIVE:
            continue
        if wanted_tags and not wanted_tags.issubset(decision.tags):
            continue
        if not query_words:
            hits.append(SearchHit(decision, 0.0))
            continue
        score, matched = score_decision(decision, query_words)
        if score > 0:
            hits.append(SearchHit(decision, score, matched))

    hits.sort(key=lambda hit: (-hit.score, -int(hit.decision.id)))
    return hits[: max(1, limit)]


# ---------- files ----------

def normalize_path(path: str) -> str:
    """Make paths comparable: forward slashes, lowercase, no leading './'."""
    cleaned = path.strip().replace("\\", "/").lower()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def path_matches(pattern: str, file_path: str) -> bool:
    """Does a path written in a decision cover this file?

    Three ways to match: the same file, a folder that contains the file,
    or a pattern such as 'src/*.py'.
    """
    pattern = normalize_path(pattern)
    target = normalize_path(file_path)
    if not pattern or not target:
        return False
    if pattern == target:
        return True
    if target.startswith(pattern.rstrip("/") + "/"):
        return True
    return fnmatch.fnmatchcase(target, pattern)


def decisions_for_file(
    decisions: Iterable[Decision],
    file_path: str,
    *,
    include_inactive: bool = False,
) -> list[Decision]:
    """All decisions that affect the given file, newest first."""
    found = [
        decision
        for decision in decisions
        if (include_inactive or decision.status == DecisionStatus.ACTIVE)
        and any(path_matches(pattern, file_path) for pattern in decision.affected_files)
    ]
    return sorted(found, key=lambda decision: -int(decision.id))


# ---------- warnings ----------

def warning_for(problems: list[InvalidDecisionFileError]) -> str | None:
    """A message about damaged files that were skipped, or None if there were none."""
    if not problems:
        return None
    count = len(problems)
    noun, verb = ("file", "was") if count == 1 else ("files", "were")
    details = "; ".join(f"{Path(p.path).name} ({p.reason})" for p in problems)
    return (
        f"Warning: {count} decision {noun} could not be read and {verb} skipped, "
        f"so these results may be incomplete: {details}"
    )