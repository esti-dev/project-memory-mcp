"""Running a function with a time limit."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TypeVar

from project_memory.errors import OperationTimeoutError

T = TypeVar("T")


def run_with_timeout(func: Callable[[], T], seconds: float) -> T:
    """Run `func` and return its result; raise OperationTimeoutError if it is too slow.

    The work runs in a daemon thread. Python cannot kill a thread, so after a timeout
    the work may still finish in the background, but the caller gets its answer at once
    and the server never hangs (and can still exit).
    """
    outcome: dict[str, object] = {}

    def target() -> None:
        try:
            outcome["value"] = func()
        except BaseException as exc:  # noqa: BLE001 - passed on to the caller below
            outcome["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(seconds)

    if thread.is_alive():
        raise OperationTimeoutError(seconds)
    if "error" in outcome:
        raise outcome["error"]  # type: ignore[misc]
    return outcome["value"]  # type: ignore[return-value]