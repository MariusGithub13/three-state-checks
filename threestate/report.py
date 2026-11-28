"""Report module: human-readable output and exit codes.

R5: every run prints "examined N of M", lists unverified items, and ends
with one verdict line. Exit codes: 0 = OK, 1 = PROBLEM, 2 = COULD_NOT_VERIFY.
"""

from __future__ import annotations

import json
from typing import TextIO
import sys

from threestate.result import Result, State

# Exit code map (R5).
EXIT_OK = 0
EXIT_PROBLEM = 1
EXIT_COULD_NOT_VERIFY = 2

_EXIT_CODES: dict[State, int] = {
    State.OK: EXIT_OK,
    State.PROBLEM: EXIT_PROBLEM,
    State.COULD_NOT_VERIFY: EXIT_COULD_NOT_VERIFY,
}

_VERDICT_LABELS: dict[State, str] = {
    State.OK: "OK",
    State.PROBLEM: "PROBLEM",
    State.COULD_NOT_VERIFY: "COULD NOT VERIFY",
}


def exit_code(result: Result) -> int:
    """Return the exit code for a Result (0, 1, or 2)."""
    return _EXIT_CODES[result.state]


def format_text(result: Result) -> str:
    """Return the full human-readable report as a string.

    Format:
        examined N of M
        [unverified section if any]
        [findings section if any]
        VERDICT: <state> [- reason]
    """
    lines: list[str] = []

    lines.append(f"examined {result.examined} of {result.total}")

    if result.unverified:
        lines.append("")
        lines.append("could not verify:")
        for item in result.unverified:
            detail = f" ({item.detail})" if item.detail else ""
            lines.append(f"  - {item.id}{detail}")

    if result.findings:
        lines.append("")
        lines.append("problems found:")
        for item in result.findings:
            detail = f" ({item.detail})" if item.detail else ""
            lines.append(f"  - {item.id}{detail}")

    lines.append("")
    verdict = _VERDICT_LABELS[result.state]
    if result.reason:
        lines.append(f"VERDICT: {verdict} - {result.reason}")
    else:
        lines.append(f"VERDICT: {verdict}")

    return "\n".join(lines)


def format_json(result: Result) -> str:
    """Return a JSON representation of the result."""
    data = {
        "state": result.state.value,
        "examined": result.examined,
        "total": result.total,
        "reason": result.reason,
        "findings": [
            {"id": i.id, "state": i.state.value, "detail": i.detail}
            for i in result.findings
        ],
        "unverified": [
            {"id": i.id, "state": i.state.value, "detail": i.detail}
            for i in result.unverified
        ],
    }
    return json.dumps(data, indent=2)


def print_report(result: Result, file: TextIO = sys.stdout) -> None:
    """Print the human-readable report to *file* (default stdout)."""
    print(format_text(result), file=file)


def print_report_json(result: Result, file: TextIO = sys.stdout) -> None:
    """Print the JSON report to *file* (default stdout)."""
    print(format_json(result), file=file)
