"""Unit tests for threestate/result.py."""

import pytest

from threestate.result import Item, Result, State, combine


# ---------------------------------------------------------------------------
# State enum
# ---------------------------------------------------------------------------

class TestState:
    def test_three_members(self):
        assert {s.value for s in State} == {"OK", "PROBLEM", "COULD_NOT_VERIFY"}


# ---------------------------------------------------------------------------
# Result construction - valid cases
# ---------------------------------------------------------------------------

class TestResultValid:
    def test_ok_full_coverage(self):
        r = Result(state=State.OK, examined=5, total=5)
        assert r.state is State.OK
        assert r.examined == 5
        assert r.total == 5
        assert r.findings == []
        assert r.unverified == []
        assert r.reason == ""

    def test_ok_zero_items(self):
        r = Result(state=State.OK, examined=0, total=0)
        assert r.state is State.OK

    def test_problem_requires_reason(self):
        item = Item(id="url1", state=State.PROBLEM, detail="404")
        r = Result(
            state=State.PROBLEM,
            examined=3,
            total=3,
            findings=[item],
            reason="broken link found",
        )
        assert r.state is State.PROBLEM
        assert r.reason == "broken link found"
        assert len(r.findings) == 1

    def test_could_not_verify_partial(self):
        item = Item(id="url2", state=State.COULD_NOT_VERIFY, detail="timeout")
        r = Result(
            state=State.COULD_NOT_VERIFY,
            examined=2,
            total=5,
            unverified=[item],
            reason="timed out",
        )
        assert r.state is State.COULD_NOT_VERIFY
        assert r.examined == 2
        assert r.total == 5

    def test_could_not_verify_full_coverage(self):
        # examined == total but state is COULD_NOT_VERIFY (e.g. nonsense control failed)
        r = Result(
            state=State.COULD_NOT_VERIFY,
            examined=5,
            total=5,
            reason="host answers 200 to nonsense",
        )
        assert r.state is State.COULD_NOT_VERIFY


# ---------------------------------------------------------------------------
# R2 guard: examined < total can never be OK
# ---------------------------------------------------------------------------

class TestR2Guard:
    def test_partial_ok_raises(self):
        with pytest.raises(ValueError, match="examined 3 of 5"):
            Result(state=State.OK, examined=3, total=5)

    def test_examined_zero_total_nonzero_raises(self):
        with pytest.raises(ValueError):
            Result(state=State.OK, examined=0, total=1)

    def test_partial_problem_allowed(self):
        # PROBLEM with partial coverage is fine
        r = Result(
            state=State.PROBLEM,
            examined=1,
            total=5,
            reason="found something",
        )
        assert r.state is State.PROBLEM

    def test_partial_cnv_allowed(self):
        r = Result(
            state=State.COULD_NOT_VERIFY,
            examined=1,
            total=5,
            reason="only got to item 1",
        )
        assert r.state is State.COULD_NOT_VERIFY


# ---------------------------------------------------------------------------
# Validation: reason required for non-OK states
# ---------------------------------------------------------------------------

class TestReasonRequired:
    def test_problem_no_reason_raises(self):
        with pytest.raises(ValueError, match="reason is required"):
            Result(state=State.PROBLEM, examined=3, total=3)

    def test_cnv_no_reason_raises(self):
        with pytest.raises(ValueError, match="reason is required"):
            Result(state=State.COULD_NOT_VERIFY, examined=3, total=5)


# ---------------------------------------------------------------------------
# Validation: count sanity
# ---------------------------------------------------------------------------

class TestCountSanity:
    def test_examined_negative_raises(self):
        with pytest.raises(ValueError, match="examined must be >= 0"):
            Result(state=State.OK, examined=-1, total=0)

    def test_total_negative_raises(self):
        with pytest.raises(ValueError, match="total must be >= 0"):
            Result(state=State.OK, examined=0, total=-1)

    def test_examined_exceeds_total_raises(self):
        with pytest.raises(ValueError, match="cannot exceed total"):
            Result(state=State.OK, examined=6, total=5)


# ---------------------------------------------------------------------------
# Item
# ---------------------------------------------------------------------------

class TestItem:
    def test_item_fields(self):
        item = Item(id="p1", state=State.PROBLEM, detail="broken")
        assert item.id == "p1"
        assert item.state is State.PROBLEM
        assert item.detail == "broken"

    def test_item_default_detail(self):
        item = Item(id="p2", state=State.OK)
        assert item.detail == ""

    def test_item_frozen(self):
        item = Item(id="p3", state=State.OK)
        with pytest.raises(Exception):
            item.id = "changed"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# combine (R4 precedence)
# ---------------------------------------------------------------------------

class TestCombine:
    def _ok(self, examined=1, total=1):
        return Result(state=State.OK, examined=examined, total=total)

    def _problem(self, reason="bad", examined=1, total=1):
        return Result(state=State.PROBLEM, examined=examined, total=total, reason=reason)

    def _cnv(self, reason="unknown", examined=1, total=1):
        return Result(state=State.COULD_NOT_VERIFY, examined=examined, total=total, reason=reason)

    def test_all_ok(self):
        r = combine([self._ok(), self._ok(), self._ok()])
        assert r.state is State.OK

    def test_problem_beats_ok(self):
        r = combine([self._ok(), self._problem()])
        assert r.state is State.PROBLEM

    def test_cnv_beats_ok(self):
        r = combine([self._ok(), self._cnv()])
        assert r.state is State.COULD_NOT_VERIFY

    def test_problem_beats_cnv(self):
        r = combine([self._cnv(), self._problem()])
        assert r.state is State.PROBLEM

    def test_problem_beats_cnv_and_ok(self):
        r = combine([self._ok(), self._cnv(), self._problem()])
        assert r.state is State.PROBLEM

    def test_counts_summed(self):
        r = combine([self._ok(examined=3, total=3), self._ok(examined=2, total=2)])
        assert r.examined == 5
        assert r.total == 5

    def test_counts_summed_mixed(self):
        r = combine([
            self._ok(examined=3, total=3),
            self._problem(examined=2, total=2),
        ])
        assert r.examined == 5
        assert r.total == 5

    def test_findings_merged(self):
        item1 = Item(id="a", state=State.PROBLEM, detail="x")
        item2 = Item(id="b", state=State.PROBLEM, detail="y")
        r1 = Result(state=State.PROBLEM, examined=1, total=1, findings=[item1], reason="r1")
        r2 = Result(state=State.PROBLEM, examined=1, total=1, findings=[item2], reason="r2")
        r = combine([r1, r2])
        assert len(r.findings) == 2
        assert {i.id for i in r.findings} == {"a", "b"}

    def test_unverified_merged(self):
        item1 = Item(id="u1", state=State.COULD_NOT_VERIFY)
        item2 = Item(id="u2", state=State.COULD_NOT_VERIFY)
        r1 = Result(state=State.COULD_NOT_VERIFY, examined=1, total=2, unverified=[item1], reason="r1")
        r2 = Result(state=State.COULD_NOT_VERIFY, examined=1, total=2, unverified=[item2], reason="r2")
        r = combine([r1, r2])
        assert len(r.unverified) == 2

    def test_combine_empty_raises(self):
        with pytest.raises(ValueError, match="empty"):
            combine([])

    def test_reason_carried_for_problem(self):
        r = combine([self._ok(), self._problem(reason="link broken")])
        assert "link broken" in r.reason

    def test_reason_carried_for_cnv(self):
        r = combine([self._ok(), self._cnv(reason="timed out")])
        assert "timed out" in r.reason

    def test_ok_reason_is_empty(self):
        r = combine([self._ok(), self._ok()])
        assert r.reason == ""
