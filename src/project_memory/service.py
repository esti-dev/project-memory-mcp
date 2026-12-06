"""The workflow of proposing, confirming and cancelling decisions.

This layer connects drafts and saved decisions. It is where the rule
"nothing is saved until the user approves" is enforced.
"""

from __future__ import annotations

from project_memory.config import Settings
from project_memory.errors import InvalidSupersedeError
from project_memory.models import Decision, DecisionContent, DecisionStatus, Draft
from project_memory.storage import DecisionStorage, DraftStorage


class DecisionService:
    def __init__(self, decisions: DecisionStorage, drafts: DraftStorage) -> None:
        self.decisions = decisions
        self.drafts = drafts

    @classmethod
    def from_settings(cls, settings: Settings) -> DecisionService:
        return cls(
            DecisionStorage(settings.decisions_dir),
            DraftStorage(settings.drafts_dir, ttl=settings.draft_ttl),
        )

    # -- helpers --

    def _require_active(self, decision_id: str) -> Decision:
        """Return the decision, or explain why it cannot be replaced."""
        decision = self.decisions.get(decision_id)
        if decision.status != DecisionStatus.ACTIVE:
            raise InvalidSupersedeError(
                decision_id,
                f"its status is '{decision.status.value}', only active decisions can be replaced.",
            )
        return decision

    # -- public API --

    def propose(self, content: DecisionContent, supersedes: str | None = None) -> Draft:
        """Create a draft. Nothing is saved as a decision yet."""
        if supersedes is not None:
            self._require_active(supersedes)
        return self.drafts.create(content, supersedes)

    def confirm(self, draft_id: str) -> Decision:
        """Turn an approved draft into a saved decision."""
        draft = self.drafts.get(draft_id)

        # Checked again now: the old decision may have changed since the proposal.
        old = self._require_active(draft.supersedes) if draft.supersedes else None

        # Step 1: write the new decision. If this fails, nothing has changed.
        new = self.decisions.add(draft.content)

        # Step 2: mark the old one. If this fails, undo step 1.
        if old is not None:
            replaced = old.model_copy(
                update={"status": DecisionStatus.SUPERSEDED, "superseded_by": new.id}
            )
            try:
                self.decisions.update(replaced)
            except BaseException:
                self.decisions.discard(new.id)
                raise

        # Step 3: remove the draft. A failure here is harmless (it expires by itself).
        try:
            self.drafts.delete(draft_id)
        except OSError:
            pass

        return new

    def cancel(self, draft_id: str) -> None:
        """Throw a draft away without saving anything."""
        self.drafts.get(draft_id)  # raises DraftNotFoundError if it does not exist
        self.drafts.delete(draft_id)