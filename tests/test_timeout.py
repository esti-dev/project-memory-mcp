"""Tests for project_memory.timeout."""

import time

import pytest

from project_memory.errors import OperationTimeoutError
from project_memory.timeout import run_with_timeout


def test_returns_the_result():
    assert run_with_timeout(lambda: 42, 1) == 42


def test_passes_errors_through():
    def broken():
        raise KeyError("x")

    with pytest.raises(KeyError):
        run_with_timeout(broken, 1)


def test_slow_function_times_out():
    with pytest.raises(OperationTimeoutError) as error:
        run_with_timeout(lambda: time.sleep(0.5), 0.05)
    assert error.value.seconds == 0.05