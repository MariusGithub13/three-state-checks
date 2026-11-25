"""Core types for three-state checks.

Every check produces a Result with one of three states:

  OK              - ran over the whole surface, found nothing wrong.
  PROBLEM         - ran and found something wrong.
  COULD_NOT_VERIFY - did not run over the whole surface; never counts as OK.

The constructor enforces R2: a result whose examined < total can never be OK.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field


class State(enum.Enum):
    OK = "OK"
    PROBLEM = "PROBLEM"
    COULD_NOT_VERIFY = "COULD_NOT_VERIFY"


# Precedence order used when combining results (R4).
# Higher value wins.
_PRECEDENCE: dict[State, int] = {
    State.OK: 0,
    State.COULD_NOT_VERIFY: 1,
    State.PROBLEM: 2,
}


@dataclass(frozen=True)
class Item:
    """A single checked item and its outcome."""

    id: str
    state: State
    detail: str = ""


@dataclass
class Result:
    """The outcome of a check run.

    Parameters
    ----------
    state:
        One of OK, PROBLEM, COULD_NOT_VERIFY.
    examined:
        Number of items the check actually looked at.
    total:
        Number of items the check was asked to look at.
    findings:
        Items whose state is PROBLEM.
    unverified:
        Items whose state is COULD_NOT_VERIFY.
    reason:
        Required for PROBLEM and COULD_NOT_VERIFY; must be empty for OK.
    """

    state: State
    examined: int
    total: int
    findings: list[Item] = field(default_factory=list)
    unverified: list[Item] = field(default_factory=list)
    reason: str = ""

    def __post_init__(self) -> None:
        # Validate counts first so error messages are unambiguous.
        if self.examined < 0:
            raise ValueError("examined must be >= 0.")
        if self.total < 0:
            raise ValueError("total must be >= 0.")
        if self.examined > self.total:
            raise ValueError(
                f"examined ({self.examined}) cannot exceed total ({self.total})."
            )
        # R2: a partial run is never OK.
        if self.state is State.OK and self.examined < self.total:
            raise ValueError(
                f"Cannot be OK: examined {self.examined} of {self.total}."
            )
        if self.state is not State.OK and not self.reason:
            raise ValueError(
                f"reason is required for state {self.state.value}."
            )


def combine(results: list[Result]) -> Result:
    """Combine a list of Results following R4 precedence rules.

    PROBLEM > COULD_NOT_VERIFY > OK.
    Counts and findings from every part are merged.

    Raises ValueError if results is empty.
    """
    if not results:
        raise ValueError("Cannot combine an empty list of results.")

    winning_state = max(results, key=lambda r: _PRECEDENCE[r.state]).state

    examined = sum(r.examined for r in results)
    total = sum(r.total for r in results)
    findings: list[Item] = []
    unverified: list[Item] = []
    for r in results:
        findings.extend(r.findings)
        unverified.extend(r.unverified)

    if winning_state is State.OK:
        reason = ""
    elif winning_state is State.PROBLEM:
        problem_reasons = [r.reason for r in results if r.state is State.PROBLEM and r.reason]
        reason = "; ".join(problem_reasons) if problem_reasons else "problem found"
    else:
        cnv_reasons = [r.reason for r in results if r.state is State.COULD_NOT_VERIFY and r.reason]
        reason = "; ".join(cnv_reasons) if cnv_reasons else "could not verify"

    return Result(
        state=winning_state,
        examined=examined,
        total=total,
        findings=findings,
        unverified=unverified,
        reason=reason,
    )
