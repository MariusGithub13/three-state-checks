"""Tests for apps/pdfcheck.

Fixtures are generated in test setup using pypdf. No files are downloaded
from the internet and no binary PDFs are committed to the repository.

PDFs used:
  text_pdf     - 3 pages, every page has a text layer.
                 Page 1: "Hello world, this is page one of the document."
                 Page 2: "Page two contains the secret word: needle found here."
                 Page 3: "Page three ends the document. Nothing more."

  partial_pdf  - 3 pages, page 2 is blank (no text layer).
                 Page 1: "First page of partial PDF, some words."
                 Page 2: (blank)
                 Page 3: "Third page of partial PDF, some more words."

  broken_pdf   - garbage bytes that cannot be parsed as a PDF.
"""

from __future__ import annotations

import io
import os
import tempfile
from typing import Generator

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from apps.pdfcheck.pdfcheck import check_pdf
from apps.pdfcheck.tests.fixtures.make_fixtures import (
    make_broken_pdf,
    make_partial_pdf,
    make_text_pdf,
)
from threestate.result import State


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------


def _write_tmp(data: bytes, suffix: str = ".pdf") -> str:
    """Write *data* to a named temp file and return its path."""
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    return path


# ------------------------------------------------------------------
# Task 1: folder, CLI skeleton, page count, broken file (P1, P6)
# ------------------------------------------------------------------


class TestBrokenFile:
    def test_broken_returns_could_not_verify(self):
        path = _write_tmp(make_broken_pdf())
        try:
            result = check_pdf(path, "anything")
        finally:
            os.unlink(path)
        assert result.state is State.COULD_NOT_VERIFY

    def test_broken_total_is_zero(self):
        path = _write_tmp(make_broken_pdf())
        try:
            result = check_pdf(path, "anything")
        finally:
            os.unlink(path)
        assert result.total == 0

    def test_broken_has_reason(self):
        path = _write_tmp(make_broken_pdf())
        try:
            result = check_pdf(path, "anything")
        finally:
            os.unlink(path)
        assert result.reason

    def test_missing_file_returns_could_not_verify(self):
        result = check_pdf("/tmp/no_such_file_ever.pdf", "term")
        assert result.state is State.COULD_NOT_VERIFY

    def test_total_is_page_count(self):
        path = _write_tmp(make_text_pdf())
        try:
            result = check_pdf(path, "absent_term_xyz")
        finally:
            os.unlink(path)
        assert result.total == 3


# ------------------------------------------------------------------
# Task 2: per-page extraction and scan rule (P2)
# ------------------------------------------------------------------


class TestScanDetection:
    def test_blank_page_marked_unverified(self):
        """Page 2 of partial_pdf has no text and must be in unverified."""
        path = _write_tmp(make_partial_pdf())
        try:
            result = check_pdf(path, "absent_term_xyz")
        finally:
            os.unlink(path)
        unverified_ids = {item.id for item in result.unverified}
        assert "page 2" in unverified_ids

    def test_blank_page_detail_mentions_scan(self):
        path = _write_tmp(make_partial_pdf())
        try:
            result = check_pdf(path, "absent_term_xyz")
        finally:
            os.unlink(path)
        for item in result.unverified:
            if item.id == "page 2":
                assert "scanned" in item.detail.lower() or "no text" in item.detail.lower()
                break
        else:
            pytest.fail("page 2 not found in unverified")

    def test_text_pages_not_marked_unverified(self):
        """Pages 1 and 3 of partial_pdf have text and must not be unverified."""
        path = _write_tmp(make_partial_pdf())
        try:
            result = check_pdf(path, "absent_term_xyz")
        finally:
            os.unlink(path)
        unverified_ids = {item.id for item in result.unverified}
        assert "page 1" not in unverified_ids
        assert "page 3" not in unverified_ids


# ------------------------------------------------------------------
# Task 3: verdict rules P3 to P5
# ------------------------------------------------------------------


class TestFoundVerdict:
    def test_term_found_in_text_pdf(self):
        """Term on page 2 of text_pdf -> PROBLEM (found)."""
        path = _write_tmp(make_text_pdf())
        try:
            result = check_pdf(path, "needle")
        finally:
            os.unlink(path)
        assert result.state is State.PROBLEM

    def test_term_found_lists_page_number(self):
        path = _write_tmp(make_text_pdf())
        try:
            result = check_pdf(path, "needle")
        finally:
            os.unlink(path)
        finding_ids = {item.id for item in result.findings}
        assert "page 2" in finding_ids

    def test_term_found_includes_context(self):
        path = _write_tmp(make_text_pdf())
        try:
            result = check_pdf(path, "needle")
        finally:
            os.unlink(path)
        for item in result.findings:
            if item.id == "page 2":
                assert "needle" in item.detail.lower()
                break
        else:
            pytest.fail("page 2 finding not found")

    def test_term_found_in_partial_pdf(self):
        """Term on page 3 of partial_pdf: found despite unread page 2 -> PROBLEM."""
        path = _write_tmp(make_partial_pdf())
        try:
            result = check_pdf(path, "third")
        finally:
            os.unlink(path)
        assert result.state is State.PROBLEM
        finding_ids = {item.id for item in result.findings}
        assert "page 3" in finding_ids

    def test_case_insensitive_by_default(self):
        path = _write_tmp(make_text_pdf())
        try:
            result = check_pdf(path, "NEEDLE")
        finally:
            os.unlink(path)
        assert result.state is State.PROBLEM

    def test_case_sensitive_misses_different_case(self):
        path = _write_tmp(make_text_pdf())
        try:
            result = check_pdf(path, "NEEDLE", case_sensitive=True)
        finally:
            os.unlink(path)
        # "needle" is lowercase in the PDF; "NEEDLE" with case_sensitive=True should not match
        finding_ids = {item.id for item in result.findings}
        assert "page 2" not in finding_ids


class TestNotFoundComplete:
    def test_absent_term_full_read_is_ok(self):
        """Term absent from text_pdf where every page has text -> OK."""
        path = _write_tmp(make_text_pdf())
        try:
            result = check_pdf(path, "xyzzy_absent_term")
        finally:
            os.unlink(path)
        assert result.state is State.OK

    def test_absent_term_full_read_reason(self):
        path = _write_tmp(make_text_pdf())
        try:
            result = check_pdf(path, "xyzzy_absent_term")
        finally:
            os.unlink(path)
        assert "not present" in result.reason
        assert "3 of 3" in result.reason

    def test_examined_equals_total_on_full_read(self):
        path = _write_tmp(make_text_pdf())
        try:
            result = check_pdf(path, "xyzzy_absent_term")
        finally:
            os.unlink(path)
        assert result.examined == result.total


class TestNotFoundPartial:
    def test_absent_term_partial_read_is_cnv(self):
        """Term absent from partial_pdf with an unread page -> COULD_NOT_VERIFY."""
        path = _write_tmp(make_partial_pdf())
        try:
            result = check_pdf(path, "xyzzy_absent_term")
        finally:
            os.unlink(path)
        assert result.state is State.COULD_NOT_VERIFY

    def test_partial_read_names_unread_page(self):
        path = _write_tmp(make_partial_pdf())
        try:
            result = check_pdf(path, "xyzzy_absent_term")
        finally:
            os.unlink(path)
        assert "page 2" in result.reason

    def test_partial_read_does_not_say_not_present(self):
        path = _write_tmp(make_partial_pdf())
        try:
            result = check_pdf(path, "xyzzy_absent_term")
        finally:
            os.unlink(path)
        assert "not present" not in result.reason.lower()

    def test_examined_less_than_total_on_partial(self):
        path = _write_tmp(make_partial_pdf())
        try:
            result = check_pdf(path, "xyzzy_absent_term")
        finally:
            os.unlink(path)
        assert result.examined < result.total


# ------------------------------------------------------------------
# Task 4: property-based test (invariant: "not present" only when all pages read)
# ------------------------------------------------------------------


class TestProperties:
    @given(
        n_pages=st.integers(min_value=1, max_value=5),
        blank_positions=st.frozensets(
            st.integers(min_value=0, max_value=4),
            max_size=3,
        ),
    )
    @settings(max_examples=50)
    def test_ok_only_when_all_pages_have_text(
        self, n_pages: int, blank_positions: frozenset[int]
    ):
        """OK state requires examined == total (every page has text).

        Build a PDF where some pages are blank and some have text.
        When we search for an absent term:
        - If any page is blank, the result must be COULD_NOT_VERIFY.
        - If no page is blank, the result must be OK.
        """
        from pypdf import PdfWriter
        from apps.pdfcheck.tests.fixtures.make_fixtures import _add_text_page, _add_blank_page

        # Clamp blank_positions to valid indices for this run
        blanks = {pos for pos in blank_positions if pos < n_pages}

        w = PdfWriter()
        for i in range(n_pages):
            if i in blanks:
                _add_blank_page(w)
            else:
                # Use fixed ASCII text long enough to pass the scan threshold
                _add_text_page(w, f"This is page {i + 1} with enough text to pass the threshold.")

        buf = io.BytesIO()
        w.write(buf)
        pdf_bytes = buf.getvalue()

        path = _write_tmp(pdf_bytes)
        try:
            result = check_pdf(path, "absent_xyzzy_42")
        finally:
            os.unlink(path)

        if blanks:
            # At least one page could not be read; must not be OK
            assert result.state is not State.OK, (
                f"Expected COULD_NOT_VERIFY with blank pages at {blanks}, "
                f"got {result.state}"
            )
        else:
            # Every page has text; absent term must give OK
            assert result.state is State.OK, (
                f"Expected OK with no blank pages, got {result.state}: {result.reason}"
            )
