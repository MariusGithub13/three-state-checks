"""Tests for threestate/report.py (task 4, R5)."""

from __future__ import annotations

import io
import json

import pytest

from threestate.result import Item, Result, State
from threestate.report import (
    EXIT_OK,
    EXIT_PROBLEM,
    EXIT_COULD_NOT_VERIFY,
    exit_code,
    format_json,
    format_text,
    print_report,
    print_report_json,
)


# ---------------------------------------------------------------------------
# Exit codes
# ---------------------------------------------------------------------------


class TestExitCodes:
    def test_ok_is_zero(self):
        r = Result(state=State.OK, examined=1, total=1)
        assert exit_code(r) == EXIT_OK
        assert EXIT_OK == 0

    def test_problem_is_one(self):
        r = Result(state=State.PROBLEM, examined=1, total=1, reason="bad")
        assert exit_code(r) == EXIT_PROBLEM
        assert EXIT_PROBLEM == 1

    def test_cnv_is_two(self):
        r = Result(state=State.COULD_NOT_VERIFY, examined=0, total=1, reason="timeout")
        assert exit_code(r) == EXIT_COULD_NOT_VERIFY
        assert EXIT_COULD_NOT_VERIFY == 2


# ---------------------------------------------------------------------------
# format_text: "examined N of M" line
# ---------------------------------------------------------------------------


class TestFormatTextExaminedLine:
    def test_examined_line_present(self):
        r = Result(state=State.OK, examined=5, total=5)
        text = format_text(r)
        assert "examined 5 of 5" in text

    def test_examined_partial(self):
        r = Result(
            state=State.COULD_NOT_VERIFY,
            examined=3,
            total=10,
            reason="partial",
        )
        text = format_text(r)
        assert "examined 3 of 10" in text

    def test_examined_zero(self):
        r = Result(state=State.COULD_NOT_VERIFY, examined=0, total=5, reason="all failed")
        text = format_text(r)
        assert "examined 0 of 5" in text


# ---------------------------------------------------------------------------
# format_text: verdict line
# ---------------------------------------------------------------------------


class TestFormatTextVerdictLine:
    def test_ok_verdict(self):
        r = Result(state=State.OK, examined=3, total=3)
        text = format_text(r)
        lines = text.splitlines()
        assert any("VERDICT" in line and "OK" in line for line in lines)

    def test_problem_verdict(self):
        r = Result(state=State.PROBLEM, examined=3, total=3, reason="link broken")
        text = format_text(r)
        lines = text.splitlines()
        assert any("VERDICT" in line and "PROBLEM" in line for line in lines)

    def test_cnv_verdict(self):
        r = Result(state=State.COULD_NOT_VERIFY, examined=1, total=3, reason="timeout")
        text = format_text(r)
        lines = text.splitlines()
        assert any("VERDICT" in line and "COULD NOT VERIFY" in line for line in lines)

    def test_verdict_includes_reason_for_problem(self):
        r = Result(state=State.PROBLEM, examined=2, total=2, reason="link broken")
        text = format_text(r)
        assert "link broken" in text

    def test_verdict_includes_reason_for_cnv(self):
        r = Result(state=State.COULD_NOT_VERIFY, examined=1, total=5, reason="host timeout")
        text = format_text(r)
        assert "host timeout" in text

    def test_ok_no_reason_in_verdict(self):
        r = Result(state=State.OK, examined=2, total=2)
        text = format_text(r)
        # Verdict line should just say OK with no trailing dash-reason
        verdict_line = next(l for l in text.splitlines() if "VERDICT" in l)
        assert verdict_line.strip() == "VERDICT: OK"


# ---------------------------------------------------------------------------
# format_text: unverified and findings sections (snapshot-style)
# ---------------------------------------------------------------------------


class TestFormatTextSections:
    def test_unverified_section_present(self):
        item = Item(id="http://x.com/page", state=State.COULD_NOT_VERIFY, detail="timeout")
        r = Result(
            state=State.COULD_NOT_VERIFY,
            examined=0,
            total=1,
            unverified=[item],
            reason="timeout",
        )
        text = format_text(r)
        assert "could not verify" in text.lower()
        assert "http://x.com/page" in text
        assert "timeout" in text

    def test_findings_section_present(self):
        item = Item(id="http://x.com/broken", state=State.PROBLEM, detail="404")
        r = Result(
            state=State.PROBLEM,
            examined=1,
            total=1,
            findings=[item],
            reason="broken link",
        )
        text = format_text(r)
        assert "problems found" in text.lower()
        assert "http://x.com/broken" in text
        assert "404" in text

    def test_no_unverified_section_when_empty(self):
        r = Result(state=State.OK, examined=3, total=3)
        text = format_text(r)
        assert "could not verify" not in text.lower()

    def test_no_findings_section_when_empty(self):
        r = Result(state=State.OK, examined=3, total=3)
        text = format_text(r)
        assert "problems found" not in text.lower()

    def test_full_snapshot_ok(self):
        r = Result(state=State.OK, examined=5, total=5)
        text = format_text(r)
        expected = "examined 5 of 5\n\nVERDICT: OK"
        assert text == expected

    def test_full_snapshot_problem(self):
        item = Item(id="url1", state=State.PROBLEM, detail="404")
        r = Result(
            state=State.PROBLEM,
            examined=3,
            total=3,
            findings=[item],
            reason="broken link found",
        )
        text = format_text(r)
        assert text.startswith("examined 3 of 3")
        assert "problems found:" in text
        assert "  - url1 (404)" in text
        assert text.endswith("VERDICT: PROBLEM - broken link found")

    def test_full_snapshot_cnv(self):
        item = Item(id="url2", state=State.COULD_NOT_VERIFY, detail="timed out")
        r = Result(
            state=State.COULD_NOT_VERIFY,
            examined=2,
            total=3,
            unverified=[item],
            reason="partial read",
        )
        text = format_text(r)
        assert text.startswith("examined 2 of 3")
        assert "could not verify:" in text
        assert "  - url2 (timed out)" in text
        assert text.endswith("VERDICT: COULD NOT VERIFY - partial read")


# ---------------------------------------------------------------------------
# format_json
# ---------------------------------------------------------------------------


class TestFormatJson:
    def test_valid_json(self):
        r = Result(state=State.OK, examined=2, total=2)
        data = json.loads(format_json(r))
        assert data["state"] == "OK"
        assert data["examined"] == 2
        assert data["total"] == 2
        assert data["findings"] == []
        assert data["unverified"] == []

    def test_problem_json(self):
        item = Item(id="u1", state=State.PROBLEM, detail="404")
        r = Result(
            state=State.PROBLEM,
            examined=1,
            total=1,
            findings=[item],
            reason="broken",
        )
        data = json.loads(format_json(r))
        assert data["state"] == "PROBLEM"
        assert data["reason"] == "broken"
        assert len(data["findings"]) == 1
        assert data["findings"][0]["id"] == "u1"
        assert data["findings"][0]["detail"] == "404"

    def test_cnv_json(self):
        item = Item(id="u2", state=State.COULD_NOT_VERIFY, detail="timeout")
        r = Result(
            state=State.COULD_NOT_VERIFY,
            examined=0,
            total=1,
            unverified=[item],
            reason="timed out",
        )
        data = json.loads(format_json(r))
        assert data["state"] == "COULD_NOT_VERIFY"
        assert len(data["unverified"]) == 1
        assert data["unverified"][0]["id"] == "u2"


# ---------------------------------------------------------------------------
# print_report / print_report_json
# ---------------------------------------------------------------------------


class TestPrintReport:
    def test_print_report_writes_to_file(self):
        r = Result(state=State.OK, examined=1, total=1)
        buf = io.StringIO()
        print_report(r, file=buf)
        output = buf.getvalue()
        assert "examined 1 of 1" in output
        assert "VERDICT: OK" in output

    def test_print_report_json_writes_to_file(self):
        r = Result(state=State.OK, examined=1, total=1)
        buf = io.StringIO()
        print_report_json(r, file=buf)
        data = json.loads(buf.getvalue())
        assert data["state"] == "OK"


# ---------------------------------------------------------------------------
# No em dashes in output (tech rule)
# ---------------------------------------------------------------------------


class TestNoEmDashes:
    def test_ok_text_no_em_dash(self):
        r = Result(state=State.OK, examined=5, total=5)
        assert "\u2014" not in format_text(r)

    def test_problem_text_no_em_dash(self):
        r = Result(state=State.PROBLEM, examined=1, total=1, reason="bad url")
        assert "\u2014" not in format_text(r)

    def test_cnv_text_no_em_dash(self):
        r = Result(
            state=State.COULD_NOT_VERIFY, examined=0, total=1, reason="failed"
        )
        assert "\u2014" not in format_text(r)
