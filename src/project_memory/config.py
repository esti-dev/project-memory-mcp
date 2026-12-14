"""Settings for Project Memory MCP.

Every value that someone might want to change lives here, in one place.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from project_memory.errors import InvalidConfigError

# ---------- fixed values (change them here) ----------

DECISIONS_FOLDER_NAME = ".decisions"
DRAFTS_FOLDER_NAME = ".drafts"

DEFAULT_DRAFT_TTL = timedelta(hours=24)  # how long a draft waits for approval
MAX_SLUG_LENGTH = 50                     # longest file-name part made from a title
ENGLISH_MIN_RATIO = 0.8                  # share of Latin letters needed to count as English
TITLE_MIN_LENGTH = 3
TITLE_MAX_LENGTH = 120
# ---------- search ----------

# How much a match is worth, depending on where the word was found.
SEARCH_WEIGHTS = {
    "title": 5.0,
    "tags": 4.0,
    "files": 3.0,
    "decision": 2.0,
    "reason": 1.0,
    "alternatives": 1.0,
}
PREFIX_MATCH_FACTOR = 0.5   # a prefix match ("auth" in "authentication") is worth half
PREFIX_MIN_LENGTH = 3       # shorter words are only matched exactly
DEFAULT_SEARCH_LIMIT = 10

# Words too common to say anything about a decision.
SEARCH_STOPWORDS = frozenset({
    "a", "an", "the", "to", "of", "for", "in", "on", "at", "and", "or",
    "is", "are", "was", "be", "we", "it", "this", "that", "with", "by", "as", "from",
})
# ---------- values that can be overridden from outside ----------

ENV_DECISIONS_DIR = "PROJECT_MEMORY_DIR"
ENV_DRAFT_TTL_HOURS = "PROJECT_MEMORY_DRAFT_TTL_HOURS"

# ---------- timeout ----------

DEFAULT_TIMEOUT_SECONDS = 10.0
ENV_TIMEOUT_SECONDS = "PROJECT_MEMORY_TIMEOUT_SECONDS"

@dataclass(frozen=True)
class Settings:
    """The settings the running server uses."""

    decisions_dir: Path
    draft_ttl: timedelta = DEFAULT_DRAFT_TTL
    operation_timeout: float = DEFAULT_TIMEOUT_SECONDS

    @property
    def drafts_dir(self) -> Path:
        return self.decisions_dir / DRAFTS_FOLDER_NAME


def _positive_number(env: Mapping[str, str], name: str, default: float) -> float:
    """Read a positive number from the environment, or use the default."""
    raw = env.get(name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        value = 0.0
    if value <= 0:
        raise InvalidConfigError(name, f"'{raw}' is not a positive number")
    return value

def find_decisions_dir(start=None, env=None) -> Path:
    env = os.environ if env is None else env
    override = env.get(ENV_DECISIONS_DIR)
    if override:
        return Path(override).expanduser().resolve()
    start = (start or Path.cwd()).resolve()
    for folder in (start, *start.parents):
        if (folder / DECISIONS_FOLDER_NAME).is_dir() or (folder / ".git").exists():
            return folder / DECISIONS_FOLDER_NAME
    return start / DECISIONS_FOLDER_NAME
    
def load_settings(start: Path | None = None, env: Mapping[str, str] | None = None) -> Settings:
    """Build the settings from the environment and the current folder."""
    env = os.environ if env is None else env
    hours = _positive_number(env, ENV_DRAFT_TTL_HOURS, DEFAULT_DRAFT_TTL.total_seconds() / 3600)
    seconds = _positive_number(env, ENV_TIMEOUT_SECONDS, DEFAULT_TIMEOUT_SECONDS)
    return Settings(
        decisions_dir=find_decisions_dir(start, env),
        draft_ttl=timedelta(hours=hours),
        operation_timeout=seconds,
    )
    # ---------- conflict check ----------

FILE_MATCH_BONUS = 6.0          # added when a decision covers a file the change touches
REJECTED_MATCH_BONUS = 4.0      # added when the change mentions a rejected alternative
DEFAULT_CONFLICT_LIMIT = 5
# ---------- size limits ----------

MAX_FIELD_LENGTH = 2000          # decision / reason text
MAX_LIST_ITEMS = 20              # alternatives, files, tags
MAX_LIST_ITEM_LENGTH = 300       # one alternative / path / tag
MAX_LIMIT = 50                   # largest number of results a tool may return
MAX_OUTPUT_CHARS = 20000         # largest answer text a tool may return
MAX_QUERY_LENGTH = 500           # search query / change description
