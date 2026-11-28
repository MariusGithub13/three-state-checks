"""Tests for demo/server.py.

Uses a local ThreadingHTTPServer instance started in fixtures.
No real network requests; getaddrinfo is mocked where needed.

Covers Tasks 4 and 5 from the spec.
"""

from __future__ import annotations

import io
import os
import socket
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from http.server import HTTPServer
from typing import Generator
from unittest.mock import patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from demo.server import (
    DemoHandler,
    _error_page,
    _extract_verdict,
    _render_page,
    _render_results,
    make_server,
)


# ------------------------------------------------------------------
# Fixtures
# ------------------------------------------------------------------


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def demo_server_port():
    """Start a demo server on a free port and yield the port number."""
    port = _free_port()
    server = make_server("127.0.0.1", port)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield port
    server.shutdown()


def _get(port: int, path: str) -> tuple[int, bytes, dict]:
    url = f"http://127.0.0.1:{port}{path}"
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), {}


def _post_form(port: int, path: str, data: dict) -> tuple[int, bytes]:
    url = f"http://127.0.0.1:{port}{path}"
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _post_multipart(port: int, path: str, fields: dict, files: dict) -> tuple[int, bytes]:
    """Post a multipart/form-data request."""
    boundary = b"----demo_test_boundary_x7z"
    body_parts: list[bytes] = []
    for name, value in fields.items():
        body_parts.append(
            b"--" + boundary + b"\r\n"
            + f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
            + (value.encode() if isinstance(value, str) else value)
            + b"\r\n"
        )
    for name, (filename, content) in files.items():
        body_parts.append(
            b"--" + boundary + b"\r\n"
            + f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode()
            + b"Content-Type: application/pdf\r\n\r\n"
            + content
            + b"\r\n"
        )
    body_parts.append(b"--" + boundary + b"--\r\n")
    body = b"".join(body_parts)

    url = f"http://127.0.0.1:{port}{path}"
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary.decode()}",
            "Content-Length": str(len(body)),
        },
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


# ------------------------------------------------------------------
# Task 4: route and form-limit tests
# ------------------------------------------------------------------


class TestGetRoutes:
    def test_root_returns_200(self, demo_server_port):
        status, body, _ = _get(demo_server_port, "/")
        assert status == 200

    def test_root_returns_html(self, demo_server_port):
        status, body, headers = _get(demo_server_port, "/")
        assert b"<html" in body.lower()

    def test_healthz_returns_200(self, demo_server_port):
        status, body, _ = _get(demo_server_port, "/healthz")
        assert status == 200

    def test_unknown_path_returns_404(self, demo_server_port):
        status, _, _ = _get(demo_server_port, "/does-not-exist")
        assert status == 404

    def test_always_200_any_path(self, demo_server_port):
        status, body, _ = _get(demo_server_port, "/always-200/anything/here")
        assert status == 200
        assert len(body) > 0

    def test_always_200_short_path(self, demo_server_port):
        status, _, _ = _get(demo_server_port, "/always-200/x")
        assert status == 200

    def test_samples_text_pdf(self, demo_server_port):
        status, body, headers = _get(demo_server_port, "/samples/text.pdf")
        assert status == 200
        assert body[:5] == b"%PDF-"

    def test_samples_scanned_pdf(self, demo_server_port):
        status, body, headers = _get(demo_server_port, "/samples/scanned.pdf")
        assert status == 200
        assert body[:5] == b"%PDF-"


class TestLinkFormLimits:
    def test_too_many_urls_rejected(self, demo_server_port):
        urls = "\n".join(f"https://example.com/{i}" for i in range(11))
        status, body = _post_form(demo_server_port, "/links", {"urls": urls})
        assert status == 400
        assert b"Too many" in body

    def test_non_http_url_rejected(self, demo_server_port):
        status, body = _post_form(
            demo_server_port, "/links", {"urls": "ftp://example.com/file"}
        )
        assert status == 400
        assert b"http" in body.lower() or b"invalid" in body.lower()

    def test_url_too_long_rejected(self, demo_server_port):
        long_url = "https://example.com/" + "a" * 500
        status, body = _post_form(demo_server_port, "/links", {"urls": long_url})
        assert status == 400

    def test_empty_submission_rejected(self, demo_server_port):
        status, body = _post_form(demo_server_port, "/links", {"urls": ""})
        assert status == 400

    def test_ssrf_private_url_refused(self, demo_server_port):
        """A URL to a private IP address must be COULD NOT VERIFY, never OK."""
        # Use a literal private IP so guard blocks it without DNS lookup.
        status, body = _post_form(
            demo_server_port, "/links", {"urls": "http://10.0.0.1/secret"}
        )
        # Page loads (200) but result must not be OK.
        assert status == 200
        body_text = body.decode("utf-8", errors="replace")
        assert "COULD NOT VERIFY" in body_text or "COULD_NOT_VERIFY" in body_text
        # Must not contain the OK verdict styling (but the CSS definition is fine)
        assert 'class="verdict-ok"' not in body_text


class TestPdfFormLimits:
    def test_pdf_too_large_rejected(self, demo_server_port):
        big_data = b"%PDF-" + b"x" * (5 * 1024 * 1024 + 1)
        status, body = _post_multipart(
            demo_server_port, "/pdf",
            {"term": "needle"},
            {"pdffile": ("big.pdf", big_data)},
        )
        assert status in (400, 413)

    def test_non_pdf_magic_rejected(self, demo_server_port):
        fake_pdf = b"NOTPDF fake content"
        status, body = _post_multipart(
            demo_server_port, "/pdf",
            {"term": "needle"},
            {"pdffile": ("fake.pdf", fake_pdf)},
        )
        assert status == 400
        assert b"PDF" in body or b"pdf" in body.lower()

    def test_empty_term_rejected(self, demo_server_port):
        from apps.pdfcheck.tests.fixtures.make_fixtures import make_text_pdf
        pdf_bytes = make_text_pdf()
        status, body = _post_multipart(
            demo_server_port, "/pdf",
            {"term": ""},
            {"pdffile": ("test.pdf", pdf_bytes)},
        )
        assert status == 400

    def test_term_too_long_rejected(self, demo_server_port):
        from apps.pdfcheck.tests.fixtures.make_fixtures import make_text_pdf
        pdf_bytes = make_text_pdf()
        long_term = "a" * 101
        status, body = _post_multipart(
            demo_server_port, "/pdf",
            {"term": long_term},
            {"pdffile": ("test.pdf", pdf_bytes)},
        )
        assert status == 400

    def test_valid_pdf_term_found(self, demo_server_port):
        """Searching for 'needle' in text.pdf should return PROBLEM."""
        from apps.pdfcheck.tests.fixtures.make_fixtures import make_text_pdf
        pdf_bytes = make_text_pdf()
        status, body = _post_multipart(
            demo_server_port, "/pdf",
            {"term": "needle"},
            {"pdffile": ("test.pdf", pdf_bytes)},
        )
        assert status == 200
        body_text = body.decode("utf-8", errors="replace")
        assert "PROBLEM" in body_text

    def test_valid_pdf_term_not_found(self, demo_server_port):
        """Searching for absent term in text.pdf should return OK."""
        from apps.pdfcheck.tests.fixtures.make_fixtures import make_text_pdf
        pdf_bytes = make_text_pdf()
        status, body = _post_multipart(
            demo_server_port, "/pdf",
            {"term": "xyzzy_absent_42"},
            {"pdffile": ("test.pdf", pdf_bytes)},
        )
        assert status == 200
        body_text = body.decode("utf-8", errors="replace")
        assert "verdict-ok" in body_text

    def test_scanned_pdf_absent_term_is_cnv(self, demo_server_port):
        """Partial PDF + absent term -> COULD NOT VERIFY."""
        from apps.pdfcheck.tests.fixtures.make_fixtures import make_partial_pdf
        pdf_bytes = make_partial_pdf()
        status, body = _post_multipart(
            demo_server_port, "/pdf",
            {"term": "xyzzy_absent_42"},
            {"pdffile": ("scan.pdf", pdf_bytes)},
        )
        assert status == 200
        body_text = body.decode("utf-8", errors="replace")
        assert "COULD NOT VERIFY" in body_text or "verdict-cnv" in body_text

    def test_temp_file_deleted_after_run(self, demo_server_port):
        """The uploaded temp file must be deleted after the check."""
        from apps.pdfcheck.tests.fixtures.make_fixtures import make_text_pdf

        created_paths: list[str] = []
        original_mkstemp = tempfile.mkstemp

        def tracking_mkstemp(*args, **kwargs):
            fd, path = original_mkstemp(*args, **kwargs)
            created_paths.append(path)
            return fd, path

        pdf_bytes = make_text_pdf()
        with patch("demo.server.tempfile.mkstemp", side_effect=tracking_mkstemp):
            _post_multipart(
                demo_server_port, "/pdf",
                {"term": "needle"},
                {"pdffile": ("test.pdf", pdf_bytes)},
            )

        # Give the server thread a moment to finish.
        time.sleep(0.1)
        for path in created_paths:
            assert not os.path.exists(path), f"Temp file still exists: {path}"


class TestHtmlEscaping:
    def test_link_output_is_html_escaped(self, demo_server_port):
        """Malicious content in URLs must not appear unescaped in output."""
        # A URL with HTML-special characters. The validator will reject it
        # (no http/https), so the error message will render the escaped input.
        malicious = "javascript:<script>alert(1)</script>"
        status, body = _post_form(demo_server_port, "/links", {"urls": malicious})
        body_text = body.decode("utf-8", errors="replace")
        # The raw alert(1) script content must not appear unescaped.
        assert "javascript:<script>" not in body_text
        # The HTML-escaped version should appear instead.
        assert "javascript:&lt;script&gt;" in body_text or status == 400

    def test_pdf_report_output_is_html_escaped(self, demo_server_port):
        """The report text shown in pre block must be HTML-escaped."""
        # We inject a term containing HTML characters.
        from apps.pdfcheck.tests.fixtures.make_fixtures import make_text_pdf
        pdf_bytes = make_text_pdf()
        term_with_html = "needle<b>bold</b>"
        status, body = _post_multipart(
            demo_server_port, "/pdf",
            {"term": term_with_html},
            {"pdffile": ("test.pdf", pdf_bytes)},
        )
        body_text = body.decode("utf-8", errors="replace")
        # The raw <b> tag must not appear unescaped inside the pre block.
        assert "<b>bold</b>" not in body_text


class TestRateLimit:
    def test_rate_limit_returns_429(self, demo_server_port):
        """After 20 requests from the same IP, the 21st gets 429."""
        from demo.limits import RateLimiter
        import demo.server as server_mod

        # Replace the rate limiter with a fresh one using a very low limit.
        old = server_mod._RATE_LIMITER
        server_mod._RATE_LIMITER = RateLimiter(max_runs=2, window_seconds=3600)
        try:
            # First two: allowed.
            for _ in range(2):
                status, _ = _post_form(demo_server_port, "/links", {"urls": ""})
                assert status in (200, 400)  # may be 400 due to empty input, not 429
            # Third: rate limited.
            status, body = _post_form(demo_server_port, "/links", {"urls": ""})
            assert status == 429
        finally:
            server_mod._RATE_LIMITER = old


# ------------------------------------------------------------------
# Task 5: Property-based test
# ------------------------------------------------------------------

class TestServerProperties:
    @given(
        lines=st.lists(
            st.text(
                alphabet=st.characters(
                    whitelist_categories=("Lu", "Ll", "Nd"),
                    whitelist_characters="/:.-_",
                ),
                min_size=1,
                max_size=80,
            ),
            min_size=1,
            max_size=12,
        )
    )
    @settings(max_examples=50)
    def test_arbitrary_submission_never_causes_server_error(
        self, lines, demo_server_port
    ):
        """The server never returns 5xx for arbitrary text input."""
        text = "\n".join(lines)
        status, _ = _post_form(demo_server_port, "/links", {"urls": text})
        assert status != 500, f"Server returned 500 for input: {text[:100]!r}"

    @given(
        lines=st.lists(
            st.text(
                alphabet=st.characters(
                    whitelist_categories=("Lu", "Ll", "Nd"),
                    whitelist_characters="/:.-_",
                ),
                min_size=1,
                max_size=80,
            ),
            min_size=1,
            max_size=10,
        )
    )
    @settings(max_examples=30)
    def test_refused_or_invalid_lines_never_ok(self, lines, demo_server_port):
        """When every submitted line is not a valid http(s) URL, result is never OK.

        Lines that are rejected at input-validation time (non-http, too long, etc.)
        cause a 400 error page. Lines that are refused by the guard at check time
        produce COULD NOT VERIFY. Neither case should produce an OK verdict.
        """
        # Filter out any accidentally valid-looking http URLs to ensure
        # the guard or validator will refuse them.
        filtered = [
            ln for ln in lines
            if not ln.startswith("http://") and not ln.startswith("https://")
        ]
        if not filtered:
            return  # nothing to test

        text = "\n".join(filtered)
        status, body = _post_form(demo_server_port, "/links", {"urls": text})
        body_text = body.decode("utf-8", errors="replace")

        # Either a 400 (validation error) or 200 with no OK verdict.
        if status == 200:
            assert 'class="verdict-ok"' not in body_text, (
                f"Got OK verdict for input with no valid http URLs: {text[:100]!r}"
            )
