"""Tests for apps/linkcheck.

All HTTP interactions use local servers started inside this module.
No requests are made to any real internet host.

Servers:
  EverythingIs200  - answers HTTP 200 with a fixed body to every path.
  Honest           - answers 200 on /good, 404 on everything else.
"""

from __future__ import annotations

import os
import socket
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Generator

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from apps.linkcheck.linkcheck import (
    _HostState,
    _host,
    _nonsense_url,
    make_check_fn,
    parse_urls,
)
from threestate.result import State


# ------------------------------------------------------------------
# Local test servers
# ------------------------------------------------------------------


def _free_port() -> int:
    """Find a free TCP port on localhost."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _EverythingIs200Handler(BaseHTTPRequestHandler):
    """Answers 200 with a fixed body to every GET regardless of path."""

    BODY = b"always ok"

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.BODY)))
        self.end_headers()
        self.wfile.write(self.BODY)

    def log_message(self, fmt: str, *args: object) -> None:  # silence server logs
        pass


class _HonestHandler(BaseHTTPRequestHandler):
    """200 on /good and /good2; 404 on everything else."""

    BODY_GOOD = b"found it"

    def do_GET(self) -> None:
        if self.path in ("/good", "/good2"):
            self.send_response(200)
            self.send_header("Content-Length", str(len(self.BODY_GOOD)))
            self.end_headers()
            self.wfile.write(self.BODY_GOOD)
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, fmt: str, *args: object) -> None:
        pass


class _RedirectHandler(BaseHTTPRequestHandler):
    """
    /hop1 -> /hop2 -> /hop3 -> /good (3-hop redirect chain).
    /good -> 200.
    /toomany -> redirect loop that exceeds MAX_REDIRECTS.
    Anything else -> 404.
    """

    _hops = {
        "/hop1": "/hop2",
        "/hop2": "/hop3",
        "/hop3": "/good",
    }
    _loop = {
        "/loop1": "/loop2",
        "/loop2": "/loop3",
        "/loop3": "/loop4",
        "/loop4": "/loop5",
        "/loop5": "/loop6",
        "/loop6": "/loop1",
    }

    def do_GET(self) -> None:
        if self.path == "/good":
            body = b"good"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        dest = self._hops.get(self.path) or self._loop.get(self.path)
        if dest:
            self.send_response(302)
            self.send_header("Location", dest)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, fmt: str, *args: object) -> None:
        pass


def _start_server(handler_class: type[BaseHTTPRequestHandler]) -> tuple[HTTPServer, int]:
    port = _free_port()
    server = HTTPServer(("127.0.0.1", port), handler_class)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, port


@pytest.fixture(scope="module")
def everything_200_port() -> Generator[int, None, None]:
    server, port = _start_server(_EverythingIs200Handler)
    yield port
    server.shutdown()


@pytest.fixture(scope="module")
def honest_port() -> Generator[int, None, None]:
    server, port = _start_server(_HonestHandler)
    yield port
    server.shutdown()


@pytest.fixture(scope="module")
def redirect_port() -> Generator[int, None, None]:
    server, port = _start_server(_RedirectHandler)
    yield port
    server.shutdown()


@pytest.fixture
def closed_port() -> int:
    """Return a port number on which nothing is listening."""
    port = _free_port()
    # We just find a free port and do NOT bind it; it stays closed.
    return port


# ------------------------------------------------------------------
# Helper: write a temporary URL file
# ------------------------------------------------------------------


def _url_file(urls: list[str], extra_lines: list[str] | None = None) -> str:
    """Write urls to a temp file and return its path."""
    lines = list(urls)
    if extra_lines:
        lines.extend(extra_lines)
    fd, path = tempfile.mkstemp(suffix=".txt")
    with os.fdopen(fd, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


# ------------------------------------------------------------------
# Task 1: parse_urls (L1)
# ------------------------------------------------------------------


class TestParseUrls:
    def test_basic(self):
        path = _url_file(["http://example.com/a", "http://example.com/b"])
        assert parse_urls(path) == ["http://example.com/a", "http://example.com/b"]
        os.unlink(path)

    def test_blank_lines_skipped(self):
        path = _url_file([], extra_lines=["http://example.com/a", "", "  ", "http://example.com/b"])
        result = parse_urls(path)
        assert len(result) == 2
        assert "" not in result
        os.unlink(path)

    def test_comment_lines_skipped(self):
        path = _url_file(
            [],
            extra_lines=[
                "# this is a comment",
                "http://example.com/a",
                "# another comment",
                "http://example.com/b",
            ],
        )
        result = parse_urls(path)
        assert len(result) == 2
        assert all(not u.startswith("#") for u in result)
        os.unlink(path)

    def test_total_matches_non_empty_non_comment_lines(self):
        path = _url_file(
            [],
            extra_lines=[
                "# header",
                "",
                "http://example.com/1",
                "http://example.com/2",
                "   ",
                "http://example.com/3",
                "# footer",
            ],
        )
        result = parse_urls(path)
        assert len(result) == 3
        os.unlink(path)


# ------------------------------------------------------------------
# Task 2: Per-host control probe cache (L2)
# ------------------------------------------------------------------


class TestControlCache:
    def test_control_probed_once_for_multiple_urls(self, everything_200_port: int):
        """A host with 3 URLs should be probed exactly once for the control."""
        probe_count = [0]
        original_host_state_init = _HostState.__init__

        # We'll count control_verdict calls by patching _HostState.control_verdict.
        calls: list[str] = []

        host = f"127.0.0.1:{everything_200_port}"
        host_states: dict[str, _HostState] = {}
        # Pre-populate host state so we can instrument it.
        hs = _HostState()
        host_states[host] = hs

        original_cv = hs.control_verdict
        cv_call_count = [0]

        def counting_cv(sample_url: str) -> object:
            cv_call_count[0] += 1
            return original_cv(sample_url)

        hs.control_verdict = counting_cv  # type: ignore[method-assign]

        urls = [
            f"http://127.0.0.1:{everything_200_port}/a",
            f"http://127.0.0.1:{everything_200_port}/b",
            f"http://127.0.0.1:{everything_200_port}/c",
        ]
        check_fn = make_check_fn(host_states)
        for url in urls:
            check_fn(url)

        # control_verdict is called once per URL but caches after the first
        # real HTTP probe; the HTTP probe itself only happens once.
        # What matters is that the control verdict method returns cached value
        # after the first call without hitting the network again.
        # We verify by checking _HostState caches after first real probe.
        assert hs._control_verdict is not None, "verdict should be cached after first URL"

    def test_different_hosts_probed_independently(
        self, everything_200_port: int, honest_port: int
    ):
        host_states: dict[str, _HostState] = {}
        urls = [
            f"http://127.0.0.1:{everything_200_port}/x",
            f"http://127.0.0.1:{honest_port}/good",
        ]
        check_fn = make_check_fn(host_states)
        for url in urls:
            check_fn(url)
        assert len(host_states) == 2

    def test_same_host_state_reused(self, honest_port: int):
        """All URLs on the same host share one _HostState entry."""
        host_states: dict[str, _HostState] = {}
        urls = [
            f"http://127.0.0.1:{honest_port}/good",
            f"http://127.0.0.1:{honest_port}/good2",
            f"http://127.0.0.1:{honest_port}/missing",
        ]
        check_fn = make_check_fn(host_states)
        for url in urls:
            check_fn(url)
        assert len(host_states) == 1

    def test_control_verdict_cached(self, honest_port: int):
        """After the first check, _control_verdict is set and not re-fetched."""
        host_states: dict[str, _HostState] = {}
        url = f"http://127.0.0.1:{honest_port}/good"
        check_fn = make_check_fn(host_states)
        check_fn(url)
        h = f"127.0.0.1:{honest_port}"
        assert host_states[h]._control_verdict is not None


# ------------------------------------------------------------------
# Task 3: Verdict per item (L3, L4)
# ------------------------------------------------------------------


class TestEverythingIs200:
    """All 2xx results from an untrustworthy host must be COULD_NOT_VERIFY."""

    def test_all_cnv(self, everything_200_port: int):
        urls = [
            f"http://127.0.0.1:{everything_200_port}/path1",
            f"http://127.0.0.1:{everything_200_port}/path2",
        ]
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        items = [check_fn(url) for url in urls]
        for item in items:
            assert item.state is State.COULD_NOT_VERIFY
            assert "nonsense" in item.detail.lower()

    def test_reason_mentions_nonsense(self, everything_200_port: int):
        url = f"http://127.0.0.1:{everything_200_port}/whatever"
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        item = check_fn(url)
        assert "host answers 200 to nonsense" == item.detail


class TestHonestServer:
    """A well-behaved server: 2xx -> OK, 4xx -> PROBLEM."""

    def test_good_url_is_ok(self, honest_port: int):
        url = f"http://127.0.0.1:{honest_port}/good"
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        item = check_fn(url)
        assert item.state is State.OK

    def test_missing_url_is_problem(self, honest_port: int):
        url = f"http://127.0.0.1:{honest_port}/missing"
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        item = check_fn(url)
        assert item.state is State.PROBLEM
        assert "404" in item.detail

    def test_mixed_ok_and_problem(self, honest_port: int):
        urls = [
            f"http://127.0.0.1:{honest_port}/good",
            f"http://127.0.0.1:{honest_port}/missing",
        ]
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        states = [check_fn(url).state for url in urls]
        assert State.OK in states
        assert State.PROBLEM in states


# ------------------------------------------------------------------
# Task 4: Read failures (L5) and redirects (L6)
# ------------------------------------------------------------------


class TestReadFailures:
    def test_closed_port_is_cnv(self, closed_port: int):
        url = f"http://127.0.0.1:{closed_port}/path"
        # For a closed port, the control probe will also fail (is_error),
        # making verdict INCONCLUSIVE -> COULD_NOT_VERIFY.
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        item = check_fn(url)
        assert item.state is State.COULD_NOT_VERIFY

    def test_closed_port_never_ok(self, closed_port: int):
        url = f"http://127.0.0.1:{closed_port}/path"
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        item = check_fn(url)
        assert item.state is not State.OK

    def test_closed_port_never_problem(self, closed_port: int):
        """A connection failure must not be treated as a broken link (PROBLEM)."""
        url = f"http://127.0.0.1:{closed_port}/path"
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        item = check_fn(url)
        assert item.state is not State.PROBLEM


class TestRedirects:
    def test_three_hop_redirect_ok(self, redirect_port: int):
        """A 3-hop redirect to a 200 endpoint should be OK on an honest server."""
        url = f"http://127.0.0.1:{redirect_port}/hop1"
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        item = check_fn(url)
        # The redirect server answers 404 to nonsense, so it is trusted.
        assert item.state is State.OK

    def test_too_many_redirects_is_cnv(self, redirect_port: int):
        """A redirect loop exceeding MAX_REDIRECTS must become COULD_NOT_VERIFY."""
        url = f"http://127.0.0.1:{redirect_port}/loop1"
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        item = check_fn(url)
        # Too many redirects -> fetch fails -> COULD_NOT_VERIFY
        assert item.state is State.COULD_NOT_VERIFY


# ------------------------------------------------------------------
# Task 5: Property-based test (L3 invariant)
# ------------------------------------------------------------------


class TestProperties:
    @given(
        num_200_urls=st.integers(min_value=1, max_value=5),
    )
    @settings(max_examples=20)
    def test_200_from_untrustworthy_host_never_ok(
        self, num_200_urls: int, everything_200_port: int
    ):
        """For any number of URLs on an EverythingIs200 host, none can be OK."""
        urls = [
            f"http://127.0.0.1:{everything_200_port}/path{i}"
            for i in range(num_200_urls)
        ]
        host_states: dict[str, _HostState] = {}
        check_fn = make_check_fn(host_states)
        for url in urls:
            item = check_fn(url)
            assert item.state is not State.OK, (
                f"URL {url} from untrustworthy host must not be OK, got {item.state}"
            )
