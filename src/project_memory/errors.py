"""Custom errors for Project Memory MCP.

Every error has:
- a message: what happened,
- a code: a fixed name that programs can check,
- a hint: what the AI model should do next.
"""


class ProjectMemoryError(Exception):
    """Base class for every error raised by this project."""

    code = "ERROR"
    hint = "Tell the user what went wrong."


class DecisionNotFoundError(ProjectMemoryError):
    """Raised when a decision ID does not exist."""

    code = "DECISION_NOT_FOUND"
    hint = "Call search_decisions with an empty query to list decisions, then use an ID from the list."

    def __init__(self, decision_id: str, existing_ids: list[str]) -> None:
        self.decision_id = decision_id
        self.existing_ids = existing_ids
        if existing_ids:
            available = ", ".join(existing_ids)
            message = f"Decision '{decision_id}' was not found. Existing decisions: {available}."
        else:
            message = f"Decision '{decision_id}' was not found. There are no decisions yet."
        super().__init__(message)


class DraftNotFoundError(ProjectMemoryError):
    """Raised when a draft ID does not exist or has expired."""

    code = "DRAFT_NOT_FOUND"
    hint = "Call propose_decision again to create a new draft, and ask the user to approve it."

    def __init__(self, draft_id: str) -> None:
        self.draft_id = draft_id
        super().__init__(
            f"Draft '{draft_id}' was not found. It may have expired or already been confirmed. "
            "Call propose_decision again to create a new draft."
        )


class InvalidDecisionFileError(ProjectMemoryError):
    """Raised when a decision file on disk is damaged or malformed."""

    code = "INVALID_DECISION_FILE"
    hint = "Ask the user to open the file named in the message and fix it by hand. Other decisions still work."

    def __init__(self, path: str, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"Decision file '{path}' is invalid: {reason}")


class NotEnglishError(ProjectMemoryError):
    """Raised when decision text is not in English."""

    code = "NOT_ENGLISH"
    hint = "Translate every text field to English, show the user both versions, then call propose_decision again."

    def __init__(self, field_name: str) -> None:
        self.field_name = field_name
        super().__init__(
            f"The field '{field_name}' does not appear to be English. "
            "Please translate it to English before proposing the decision."
        )


class InvalidConfigError(ProjectMemoryError):
    """Raised when a setting has a value that cannot be used."""

    code = "INVALID_CONFIG"
    hint = "Ask the user to fix the setting named in the message and restart the server."

    def __init__(self, setting: str, problem: str) -> None:
        self.setting = setting
        super().__init__(f"Invalid setting {setting}: {problem}")


class InvalidSupersedeError(ProjectMemoryError):
    """Raised when a decision cannot be replaced (for example, it is not active)."""

    code = "INVALID_SUPERSEDE"
    hint = "Only active decisions can be replaced. Use search_decisions to find the active one."

    def __init__(self, decision_id: str, problem: str) -> None:
        self.decision_id = decision_id
        super().__init__(f"Decision '{decision_id}' cannot be superseded: {problem}")

class OperationTimeoutError(ProjectMemoryError):
    """Raised when an operation takes longer than the allowed time."""

    code = "TIMEOUT"
    hint = (
        "The operation may still finish in the background. Check with search_decisions "
        "before trying again, so you do not create a duplicate."
    )

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        super().__init__(f"The operation did not finish within {seconds:g} seconds.")