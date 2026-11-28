"""Tests for threestate/runner.py (task 3, R3)."""

from __future__ import annotations

import time

import pytest

from threestate.result import Item, State
from threestate.runner import run, DEFAULT_TIMEOUT


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ok_check(item: str) -> Item:
    return Item(id=item, state=State.OK)


def _problem_check(item: str) -> Item:
    return Item(id=item, state=State.PROBLEM, detail="broken")


def _cnv_check(item: str) -> Item:
    return Item(id=item, state=State.COULD_NOT_VERIFY, detail="unreadable")


def _raise_check(item: str) -> Item:
    raise RuntimeError("simulated failure")


def _hang_check(item: str) -> Item:
    time.sleep(9999)
    return Item(id=item, state=State.OK)  # never reached


# ---------------------------------------------------------------------------
# Basic outcomes
# ---------------------------------------------------------------------------


class TestRunnerBasic:
    def test_all_ok(self):
        result = run(["a", "b", "c"], _ok_check)
        assert result.state is State.OK
        assert result.examined == 3
        assert result.total == 3

    def test_one_problem(self):
        def mixed(item: str) -> Item:
            if item == "b":
                return _problem_check(item)
            return _ok_check(item)

        result = run(["a", "b", "c"], mixed)
        assert result.state is State.PROBLEM
        assert len(result.findings) == 1
        assert result.findings[0].id == "b"
        assert result.examined == 3
        assert result.total == 3

    def test_all_problem(self):
        result = run(["x", "y"], _problem_check)
        assert result.state is State.PROBLEM
        assert result.examined == 2
        assert len(result.findings) == 2

    def test_one_cnv(self):
        def mixed(item: str) -> Item:
            if item == "b":
                return _cnv_check(item)
            return _ok_check(item)

        result = run(["a", "b", "c"], mixed)
        assert result.state is State.COULD_NOT_VERIFY
        assert len(result.unverified) == 1
        assert result.unverified[0].id == "b"
        # examined counts only OK and PROBLEM items (not unverified)
        assert result.examined == 2
        assert result.total == 3

    def test_problem_beats_cnv(self):
        def mixed(item: str) -> Item:
            if item == "a":
                return _problem_check(item)
            return _cnv_check(item)

        result = run(["a", "b"], mixed)
        assert result.state is State.PROBLEM


# ---------------------------------------------------------------------------
# R3: exception and timeout handling
# ---------------------------------------------------------------------------


class TestRunnerR3:
    def test_raising_check_becomes_cnv(self):
        result = run(["item1"], _raise_check)
        assert result.state is State.COULD_NOT_VERIFY
        assert len(result.unverified) == 1
        item = result.unverified[0]
        assert item.id == "item1"
        assert "exception" in item.detail.lower()
        assert "simulated failure" in item.detail

    def test_raising_detail_contains_message(self):
        def boom(item: str) -> Item:
            raise ValueError("something went wrong")

        result = run(["x"], boom)
        assert "something went wrong" in result.unverified[0].detail

    def test_exception_item_not_examined(self):
        result = run(["item1"], _raise_check)
        assert result.examined == 0
        assert result.total == 1

    def test_mixed_ok_and_raise(self):
        def mixed(item: str) -> Item:
            if item == "bad":
                raise OSError("disk error")
            return _ok_check(item)

        result = run(["good", "bad"], mixed)
        assert result.state is State.COULD_NOT_VERIFY
        assert result.examined == 1
        assert result.total == 2
        assert len(result.unverified) == 1
        assert result.unverified[0].id == "bad"

    def test_problem_found_despite_exception(self):
        def mixed(item: str) -> Item:
            if item == "broken":
                return _problem_check(item)
            raise RuntimeError("network error")

        result = run(["broken", "timeout_item"], mixed)
        assert result.state is State.PROBLEM
        assert len(result.findings) == 1

    def test_timeout_becomes_cnv(self):
        result = run(["slow"], _hang_check, timeout=0.05)
        assert result.state is State.COULD_NOT_VERIFY
        assert len(result.unverified) == 1
        assert result.unverified[0].id == "slow"
        assert "timed out" in result.unverified[0].detail

    def test_timeout_item_not_examined(self):
        result = run(["slow"], _hang_check, timeout=0.05)
        assert result.examined == 0
        assert result.total == 1

    def test_timeout_mixed_with_ok(self):
        def mixed(item: str) -> Item:
            if item == "slow":
                time.sleep(9999)
            return _ok_check(item)

        result = run(["fast", "slow"], mixed, timeout=0.05)
        assert result.state is State.COULD_NOT_VERIFY
        assert result.examined == 1
        assert result.total == 2


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


class TestRunnerValidation:
    def test_empty_items_raises(self):
        with pytest.raises(ValueError, match="empty"):
            run([], _ok_check)

    def test_zero_timeout_raises(self):
        with pytest.raises(ValueError, match="timeout"):
            run(["a"], _ok_check, timeout=0)

    def test_negative_timeout_raises(self):
        with pytest.raises(ValueError, match="timeout"):
            run(["a"], _ok_check, timeout=-1)


# ---------------------------------------------------------------------------
# Counts
# ---------------------------------------------------------------------------


class TestRunnerCounts:
    def test_total_always_equals_input_length(self):
        items = ["a", "b", "c", "d", "e"]
        result = run(items, _ok_check)
        assert result.total == len(items)

    def test_examined_excludes_unverified(self):
        def mixed(item: str) -> Item:
            if item in ("b", "d"):
                raise RuntimeError("fail")
            return _ok_check(item)

        result = run(["a", "b", "c", "d", "e"], mixed)
        assert result.total == 5
        assert result.examined == 3  # a, c, e
        assert len(result.unverified) == 2
