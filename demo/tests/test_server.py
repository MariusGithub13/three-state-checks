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
    _is_trusted_proxy,
    _load_trusted_proxies,
    _render_page,
    _render_results,
    _client_ip,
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


# ------------------------------------------------------------------
# Task 8: DEMO_TRUSTED_PROXIES / _client_ip tests (D13)
# ------------------------------------------------------------------

class _FakeHandler:
    """Minimal stand-in for DemoHandler used by _client_ip unit tests."""

    def __init__(self, peer_ip: str, xff: str | None = None):
        self.client_address = (peer_ip, 12345)
        self.headers: dict[str, str] = {}
        if xff is not None:
            self.headers["X-Forwarded-For"] = xff

    def get(self, key: str, default: str = "") -> str:  # match headers.get API
        return self.headers.get(key, default)


# Patch headers to support the .get() call in _client_ip.
class _Headers(dict):
    pass


def _make_handler(peer_ip: str, xff: str | None = None) -> _FakeHandler:
    h = _FakeHandler.__new__(_FakeHandler)
    h.client_address = (peer_ip, 12345)
    headers = _Headers()
    if xff is not None:
        headers["X-Forwarded-For"] = xff
    h.headers = headers
    return h


class TestTrustedProxies:
    """Unit tests for _load_trusted_proxies, _is_trusted_proxy, and _client_ip."""

    # --- _load_trusted_proxies ---

    def test_default_is_loopback(self, monkeypatch):
        monkeypatch.delenv("DEMO_TRUSTED_PROXIES", raising=False)
        nets = _load_trusted_proxies()
        assert len(nets) == 1
        import ipaddress
        assert ipaddress.ip_address("127.0.0.1") in nets[0]

    def test_single_ip(self, monkeypatch):
        monkeypatch.setenv("DEMO_TRUSTED_PROXIES", "10.0.0.1")
        nets = _load_trusted_proxies()
        import ipaddress
        assert any(ipaddress.ip_address("10.0.0.1") in n for n in nets)

    def test_cidr_range(self, monkeypatch):
        monkeypatch.setenv("DEMO_TRUSTED_PROXIES", "10.0.0.0/8")
        nets = _load_trusted_proxies()
        import ipaddress
        assert any(ipaddress.ip_address("10.1.2.3") in n for n in nets)
        assert not any(ipaddress.ip_address("192.168.1.1") in n for n in nets)

    def test_multiple_entries(self, monkeypatch):
        monkeypatch.setenv("DEMO_TRUSTED_PROXIES", "10.0.0.1,192.168.0.0/16")
        nets = _load_trusted_proxies()
        import ipaddress
        assert any(ipaddress.ip_address("10.0.0.1") in n for n in nets)
        assert any(ipaddress.ip_address("192.168.5.5") in n for n in nets)

    def test_malformed_entry_is_ignored(self, monkeypatch):
        monkeypatch.setenv("DEMO_TRUSTED_PROXIES", "not-an-ip,127.0.0.1")
        nets = _load_trusted_proxies()
        import ipaddress
        assert any(ipaddress.ip_address("127.0.0.1") in n for n in nets)

    # --- _is_trusted_proxy ---

    def test_trusted_loopback(self, monkeypatch):
        """127.0.0.1 is trusted by default."""
        monkeypatch.delenv("DEMO_TRUSTED_PROXIES", raising=False)
        import demo.server as srv
        old = srv._TRUSTED_PROXY_NETWORKS
        srv._TRUSTED_PROXY_NETWORKS = _load_trusted_proxies()
        try:
            assert _is_trusted_proxy("127.0.0.1")
        finally:
            srv._TRUSTED_PROXY_NETWORKS = old

    def test_untrusted_public_ip(self, monkeypatch):
        """A public IP is not trusted when only loopback is configured."""
        monkeypatch.delenv("DEMO_TRUSTED_PROXIES", raising=False)
        import demo.server as srv
        old = srv._TRUSTED_PROXY_NETWORKS
        srv._TRUSTED_PROXY_NETWORKS = _load_trusted_proxies()
        try:
            assert not _is_trusted_proxy("1.2.3.4")
        finally:
            srv._TRUSTED_PROXY_NETWORKS = old

    # --- _client_ip: the three cases ---

    def test_trusted_peer_with_xff_uses_last_entry(self, monkeypatch):
        """Case 1: trusted peer + XFF header -> last XFF entry is the client IP."""
        import demo.server as srv
        import ipaddress
        old = srv._TRUSTED_PROXY_NETWORKS
        srv._TRUSTED_PROXY_NETWORKS = [ipaddress.ip_network("127.0.0.1/32")]
        try:
            handler = _make_handler("127.0.0.1", xff="203.0.113.10, 10.0.0.1")
            assert _client_ip(handler) == "10.0.0.1"
        finally:
            srv._TRUSTED_PROXY_NETWORKS = old

    def test_trusted_peer_without_xff_uses_peer(self, monkeypatch):
        """Trusted peer but no XFF header -> fall back to peer address."""
        import demo.server as srv
        import ipaddress
        old = srv._TRUSTED_PROXY_NETWORKS
        srv._TRUSTED_PROXY_NETWORKS = [ipaddress.ip_network("127.0.0.1/32")]
        try:
            handler = _make_handler("127.0.0.1")
            assert _client_ip(handler) == "127.0.0.1"
        finally:
            srv._TRUSTED_PROXY_NETWORKS = old

    def test_untrusted_peer_with_xff_ignores_xff(self, monkeypatch):
        """Case 3: untrusted peer + XFF present -> peer address used, XFF ignored."""
        import demo.server as srv
        import ipaddress
        old = srv._TRUSTED_PROXY_NETWORKS
        srv._TRUSTED_PROXY_NETWORKS = [ipaddress.ip_network("127.0.0.1/32")]
        try:
            handler = _make_handler("5.6.7.8", xff="203.0.113.99, 10.0.0.1")
            assert _client_ip(handler) == "5.6.7.8"
        finally:
            srv._TRUSTED_PROXY_NETWORKS = old

    def test_trusted_cidr_peer_uses_last_xff(self, monkeypatch):
        """A trusted CIDR proxy also triggers XFF handling."""
        import demo.server as srv
        import ipaddress
        old = srv._TRUSTED_PROXY_NETWORKS
        srv._TRUSTED_PROXY_NETWORKS = [ipaddress.ip_network("10.0.0.0/8")]
        try:
            handler = _make_handler("10.5.5.5", xff="203.0.113.1, 172.16.0.1")
            assert _client_ip(handler) == "172.16.0.1"
        finally:
            srv._TRUSTED_PROXY_NETWORKS = old


# ------------------------------------------------------------------
# Task 9: DEMO_SELF_HOSTS tests (D14)
# ------------------------------------------------------------------


class TestSelfHosts:
    """Tests for D14: DEMO_SELF_HOSTS handling in the server and pinned_fetch."""

    def test_self_host_serves_200_for_every_path(self, demo_server_port):
        """When Host header matches a self-host, every path gets 200."""
        import urllib.request

        self_host = "demo.example.com"
        with patch.dict(os.environ, {"DEMO_SELF_HOSTS": self_host}):
            url = f"http://127.0.0.1:{demo_server_port}/totally-random-path/xyz"
            req = urllib.request.Request(url, headers={"Host": self_host})
            with urllib.request.urlopen(req) as resp:
                assert resp.status == 200

    def test_self_host_serves_200_for_nonsense_path(self, demo_server_port):
        """The nonsense control path also gets 200 from a self-host."""
        import urllib.request

        self_host = "demo.example.com"
        with patch.dict(os.environ, {"DEMO_SELF_HOSTS": self_host}):
            nonsense = f"http://127.0.0.1:{demo_server_port}/zxqvbmnpwrst12345678901234"
            req = urllib.request.Request(nonsense, headers={"Host": self_host})
            with urllib.request.urlopen(req) as resp:
                assert resp.status == 200

    def test_self_host_link_check_gives_could_not_verify(self, demo_server_port):
        """Submitting a self-host URL to /links must give COULD NOT VERIFY.

        The control probe returns 200 (self-host answers 200 to everything),
        so the host is UNTRUSTWORTHY -> COULD NOT VERIFY with reason
        "host answers 200 to nonsense".
        """
        import demo.server as server_mod
        from demo.limits import RateLimiter

        self_host = "demo.example.com"
        url = f"http://{self_host}:{demo_server_port}/any-page"
        old_limiter = server_mod._RATE_LIMITER
        server_mod._RATE_LIMITER = RateLimiter(max_runs=20, window_seconds=3600)
        try:
            with patch.dict(os.environ, {"DEMO_SELF_HOSTS": self_host}):
                status, body = _post_form(demo_server_port, "/links", {"urls": url})
        finally:
            server_mod._RATE_LIMITER = old_limiter
        assert status == 200
        body_text = body.decode("utf-8", errors="replace")
        assert "COULD NOT VERIFY" in body_text or "COULD_NOT_VERIFY" in body_text
        assert 'class="verdict-ok"' not in body_text

    def test_non_self_host_uses_guard(self, demo_server_port):
        """A host not in DEMO_SELF_HOSTS still goes through the full SSRF guard."""
        import demo.server as server_mod
        from demo.limits import RateLimiter

        old_limiter = server_mod._RATE_LIMITER
        server_mod._RATE_LIMITER = RateLimiter(max_runs=20, window_seconds=3600)
        try:
            with patch.dict(os.environ, {"DEMO_SELF_HOSTS": "demo.example.com"}):
                status, body = _post_form(
                    demo_server_port, "/links", {"urls": "http://10.0.0.1/secret"}
                )
        finally:
            server_mod._RATE_LIMITER = old_limiter
        assert status == 200
        body_text = body.decode("utf-8", errors="replace")
        assert "COULD NOT VERIFY" in body_text or "COULD_NOT_VERIFY" in body_text
        assert 'class="verdict-ok"' not in body_text

    def test_self_host_name_wrong_port_refused(self):
        """A URL with the self-host name but a different port must be refused."""
        from demo.pinned_fetch import PinnedFetchError, pinned_fetch

        self_host = "demo.example.com"
        own_port = 8080
        attacker_port = 22  # Different from own_port.

        with pytest.raises(PinnedFetchError) as exc_info:
            pinned_fetch(
                f"http://{self_host}:{attacker_port}/",
                self_hosts=frozenset([self_host]),
                own_port=own_port,
            )
        reason = str(exc_info.value).lower()
        assert "port" in reason or "wrong" in reason

    def test_self_host_correct_port_connects_to_loopback(self):
        """A self-host URL on the correct port connects to 127.0.0.1, not DNS."""
        from demo.pinned_fetch import PinnedFetchError, pinned_fetch

        self_host = "demo.example.com"
        own_port = 8080

        connect_calls: list[str] = []

        def mock_create_connection(address, *args, **kwargs):
            connect_calls.append(address[0])
            raise ConnectionRefusedError("mock: recording target only")

        with patch("socket.create_connection", side_effect=mock_create_connection):
            with pytest.raises(PinnedFetchError):
                pinned_fetch(
                    f"http://{self_host}:{own_port}/path",
                    self_hosts=frozenset([self_host]),
                    own_port=own_port,
                )

        assert connect_calls, "create_connection was not called"
        assert connect_calls[0] == "127.0.0.1", (
            f"Expected connection to 127.0.0.1 for self-host, got {connect_calls[0]!r}"
        )

    def test_no_self_hosts_js_uses_null(self, demo_server_port):
        """Without DEMO_SELF_HOSTS, the page JS sets selfHost to null."""
        env = {k: v for k, v in os.environ.items() if k != "DEMO_SELF_HOSTS"}
        with patch.dict(os.environ, env, clear=True):
            status, body, _ = _get(demo_server_port, "/")
        assert status == 200
        body_text = body.decode("utf-8", errors="replace")
        assert "selfHost = null" in body_text

    def test_self_hosts_env_sets_js_variable(self, demo_server_port):
        """With DEMO_SELF_HOSTS set, the page JS contains the self-host name."""
        with patch.dict(os.environ, {"DEMO_SELF_HOSTS": "demo.example.com"}):
            status, body, _ = _get(demo_server_port, "/")
        assert status == 200
        body_text = body.decode("utf-8", errors="replace")
        assert "demo.example.com" in body_text


# ------------------------------------------------------------------
# Task 10: regression test for self-host bypass before address guard
# ------------------------------------------------------------------


class TestSelfHostBypassBeforeAddressGuard:
    """Regression test for the bug found on 28.11.

    Before the fix, check_url_allowed ran BEFORE the D14 self-host bypass
    in make_check_fn (and in _HostState.control_verdict).  When the
    self-host's public IP appeared in DEMO_BLOCKED_IPS, the guard fired
    first and returned "address not allowed", instead of routing the
    request to 127.0.0.1 and discovering the CONTROL reason.

    The fix: a URL whose hostname is in self_hosts with the correct port
    (or no explicit port) skips the DNS guard entirely and uses the
    self-host bypass path.  The result must be COULD NOT VERIFY with the
    reason "host answers 200 to nonsense", not "address not allowed".
    """

    def test_self_host_blocked_ip_gives_control_cnv_not_guard_refusal(
        self, demo_server_port
    ):
        """Live-server bug: self-host IP in DEMO_BLOCKED_IPS -> control CNV, not 'address not allowed'.

        Setup:
        - demo.example.com is a self-host (DEMO_SELF_HOSTS).
        - getaddrinfo for demo.example.com returns 1.2.3.4.
        - 1.2.3.4 is in DEMO_BLOCKED_IPS.
        - The demo server itself answers 200 to every path, including nonsense.

        Expected: COULD NOT VERIFY with reason "host answers 200 to nonsense"
        (the control probe fires via 127.0.0.1 and finds the host
        untrustworthy), never "address not allowed".
        """
        import demo.server as server_mod
        from demo.limits import RateLimiter
        from demo.server import _run_linkcheck

        self_host = "demo.example.com"
        blocked_ip = "1.2.3.4"
        # The URL has no explicit port so the scheme default applies;
        # the self-host bypass must trigger before the guard.
        url = f"http://{self_host}/any-page"

        # Mock getaddrinfo so demo.example.com resolves to the blocked IP.
        # No real DNS is used.
        def mock_getaddrinfo(host, port, *args, **kwargs):
            if host == self_host:
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (blocked_ip, port or 80))]
            # Allow 127.0.0.1 through for the actual self-host connection.
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, port or 80))]

        old_limiter = server_mod._RATE_LIMITER
        server_mod._RATE_LIMITER = RateLimiter(max_runs=20, window_seconds=3600)
        try:
            with patch.dict(
                os.environ,
                {"DEMO_SELF_HOSTS": self_host, "DEMO_BLOCKED_IPS": blocked_ip},
            ):
                with patch("socket.getaddrinfo", side_effect=mock_getaddrinfo):
                    report_text, code = _run_linkcheck([url], own_port=demo_server_port)
        finally:
            server_mod._RATE_LIMITER = old_limiter

        # Must be COULD NOT VERIFY (exit code 2), not OK (0) or PROBLEM (1).
        assert code == 2, f"Expected exit code 2, got {code}. Report:\n{report_text}"

        # The reason must be the control reason, not the guard refusal.
        assert "address not allowed" not in report_text, (
            "Guard fired before self-host bypass. Report:\n" + report_text
        )
        assert "nonsense" in report_text.lower() or "200" in report_text, (
            "Expected control-probe reason in report. Report:\n" + report_text
        )
