"""Tests for threestate/control.py (task 5)."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from threestate.control import (
    ControlVerdict,
    evaluate,
    is_trustworthy,
)


# ---------------------------------------------------------------------------
# Minimal Probe implementation for tests
# ---------------------------------------------------------------------------


@dataclass
class FakeProbe:
    _status: int
    _is_error: bool = False

    @property
    def status(self) -> int:
        return self._status

    @property
    def is_error(self) -> bool:
        return self._is_error


def ok_probe(status: int = 200) -> FakeProbe:
    return FakeProbe(_status=status)


def error_probe() -> FakeProbe:
    return FakeProbe(_status=0, _is_error=True)


# ---------------------------------------------------------------------------
# Control probe returns a rejection status -> TRUSTWORTHY
# ---------------------------------------------------------------------------


class TestTrustworthy:
    def test_control_404_is_trustworthy(self):
        result = evaluate(ok_probe(200), ok_probe(404))
        assert result.verdict is ControlVerdict.TRUSTWORTHY

    def test_control_410_is_trustworthy(self):
        result = evaluate(ok_probe(200), ok_probe(410))
        assert result.verdict is ControlVerdict.TRUSTWORTHY

    def test_control_400_is_trustworthy(self):
        result = evaluate(ok_probe(200), ok_probe(400))
        assert result.verdict is ControlVerdict.TRUSTWORTHY

    def test_control_401_is_trustworthy(self):
        result = evaluate(ok_probe(200), ok_probe(401))
        assert result.verdict is ControlVerdict.TRUSTWORTHY

    def test_control_403_is_trustworthy(self):
        result = evaluate(ok_probe(200), ok_probe(403))
        assert result.verdict is ControlVerdict.TRUSTWORTHY

    def test_control_405_is_trustworthy(self):
        result = evaluate(ok_probe(200), ok_probe(405))
        assert result.verdict is ControlVerdict.TRUSTWORTHY

    def test_trustworthy_has_reason(self):
        result = evaluate(ok_probe(200), ok_probe(404))
        assert result.reason
        assert "404" in result.reason


# ---------------------------------------------------------------------------
# Control probe returns 2xx -> UNTRUSTWORTHY
# ---------------------------------------------------------------------------


class TestUntrustworthy:
    def test_control_200_is_untrustworthy(self):
        result = evaluate(ok_probe(200), ok_probe(200))
        assert result.verdict is ControlVerdict.UNTRUSTWORTHY

    def test_control_201_is_untrustworthy(self):
        result = evaluate(ok_probe(200), ok_probe(201))
        assert result.verdict is ControlVerdict.UNTRUSTWORTHY

    def test_control_204_is_untrustworthy(self):
        result = evaluate(ok_probe(404), ok_probe(204))
        assert result.verdict is ControlVerdict.UNTRUSTWORTHY

    def test_untrustworthy_has_reason(self):
        result = evaluate(ok_probe(200), ok_probe(200))
        assert result.reason
        assert "200" in result.reason
        assert "nonsense" in result.reason.lower()


# ---------------------------------------------------------------------------
# Control probe errors -> INCONCLUSIVE
# ---------------------------------------------------------------------------


class TestInconclusive:
    def test_control_error_is_inconclusive(self):
        result = evaluate(ok_probe(200), error_probe())
        assert result.verdict is ControlVerdict.INCONCLUSIVE

    def test_inconclusive_reason_mentions_error(self):
        result = evaluate(ok_probe(200), error_probe())
        assert result.reason
        assert "error" in result.reason.lower()

    def test_control_3xx_is_inconclusive(self):
        result = evaluate(ok_probe(200), ok_probe(301))
        assert result.verdict is ControlVerdict.INCONCLUSIVE

    def test_control_302_is_inconclusive(self):
        result = evaluate(ok_probe(200), ok_probe(302))
        assert result.verdict is ControlVerdict.INCONCLUSIVE

    def test_control_500_is_inconclusive(self):
        result = evaluate(ok_probe(200), ok_probe(500))
        assert result.verdict is ControlVerdict.INCONCLUSIVE

    def test_control_503_is_inconclusive(self):
        result = evaluate(ok_probe(200), ok_probe(503))
        assert result.verdict is ControlVerdict.INCONCLUSIVE

    def test_inconclusive_has_reason(self):
        result = evaluate(ok_probe(200), ok_probe(500))
        assert result.reason
        assert "500" in result.reason


# ---------------------------------------------------------------------------
# is_trustworthy helper
# ---------------------------------------------------------------------------


class TestIsTrustworthy:
    def test_true_when_trustworthy(self):
        assert is_trustworthy(ok_probe(200), ok_probe(404)) is True

    def test_false_when_untrustworthy(self):
        assert is_trustworthy(ok_probe(200), ok_probe(200)) is False

    def test_false_when_inconclusive(self):
        assert is_trustworthy(ok_probe(200), error_probe()) is False

    def test_false_on_3xx_control(self):
        assert is_trustworthy(ok_probe(200), ok_probe(301)) is False


# ---------------------------------------------------------------------------
# Real probe status does not affect verdict
# (only the control probe status matters for the verdict)
# ---------------------------------------------------------------------------


class TestRealProbeIgnored:
    def test_real_404_control_404_still_trustworthy(self):
        # Even if the real probe is 404, what matters is control is 404.
        result = evaluate(ok_probe(404), ok_probe(404))
        assert result.verdict is ControlVerdict.TRUSTWORTHY

    def test_real_error_control_404_still_trustworthy(self):
        result = evaluate(error_probe(), ok_probe(404))
        assert result.verdict is ControlVerdict.TRUSTWORTHY

    def test_real_error_control_200_still_untrustworthy(self):
        result = evaluate(error_probe(), ok_probe(200))
        assert result.verdict is ControlVerdict.UNTRUSTWORTHY
