"""Control helper: nonsense-control logic for probes.

A "control" is a deliberate nonsense probe sent to a host before trusting
any real answer from it. If the host answers the same way to nonsense as it
does to a real request, the real answer is untrustworthy (R3).

Usage pattern
-------------
1. Send the real probe -> get `real_response`.
2. Send the nonsense probe -> get `control_response`.
3. Call `evaluate(real_response, control_response)` to get a ControlResult.

The two response objects must implement the `Probe` protocol: they expose
a boolean `is_error` and an integer `status` (HTTP-style: 200, 404, etc.).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol, runtime_checkable


class ControlVerdict(Enum):
    """Outcome of comparing a real probe against a nonsense control probe."""

    TRUSTWORTHY = "TRUSTWORTHY"
    """The host correctly rejected the nonsense; real answer can be trusted."""

    UNTRUSTWORTHY = "UNTRUSTWORTHY"
    """The host answered the nonsense the same way it answered the real probe;
    real answer is not meaningful."""

    INCONCLUSIVE = "INCONCLUSIVE"
    """The control probe itself failed (network error, timeout); cannot decide."""


@runtime_checkable
class Probe(Protocol):
    """Minimal interface for a probe response."""

    @property
    def status(self) -> int:
        """HTTP-style status code (e.g. 200, 404)."""
        ...

    @property
    def is_error(self) -> bool:
        """True when the probe could not complete (timeout, network error)."""
        ...


@dataclass(frozen=True)
class ControlResult:
    """Result of a control evaluation."""

    verdict: ControlVerdict
    reason: str


# Status codes that indicate the host correctly rejected the nonsense path.
_REJECTION_STATUSES: frozenset[int] = frozenset({404, 410, 400, 401, 403, 405})


def evaluate(real: Probe, control: Probe) -> ControlResult:
    """Decide whether *real* can be trusted given *control*.

    Rules
    -----
    - If the control probe errored (network error, timeout), return
      INCONCLUSIVE: we cannot decide either way.
    - If the control probe returned a rejection status (4xx that signals
      "this path does not exist"), the host is TRUSTWORTHY.
    - If the control probe returned a 2xx status (success), the host
      answers 200 to nonsense and is UNTRUSTWORTHY.
    - Anything else (3xx, 5xx) is INCONCLUSIVE.
    """
    if control.is_error:
        return ControlResult(
            verdict=ControlVerdict.INCONCLUSIVE,
            reason="control probe failed with an error",
        )

    if control.status in _REJECTION_STATUSES:
        return ControlResult(
            verdict=ControlVerdict.TRUSTWORTHY,
            reason=f"control probe returned {control.status} (rejection)",
        )

    if 200 <= control.status < 300:
        return ControlResult(
            verdict=ControlVerdict.UNTRUSTWORTHY,
            reason=f"control probe returned {control.status} (success on nonsense)",
        )

    # 3xx redirects or 5xx server errors: cannot conclude.
    return ControlResult(
        verdict=ControlVerdict.INCONCLUSIVE,
        reason=f"control probe returned {control.status} (inconclusive)",
    )


def is_trustworthy(real: Probe, control: Probe) -> bool:
    """Return True only when the host is confirmed TRUSTWORTHY."""
    return evaluate(real, control).verdict is ControlVerdict.TRUSTWORTHY
