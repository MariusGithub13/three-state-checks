"""Tests for the SSRF guard hook in apps/linkcheck.

Verifies that:
- A URL that the guard refuses becomes COULD_NOT_VERIFY.
- A redirect to a private address is refused as COULD_NOT_VERIFY.
- With no guard, behaviour is unchanged (existing tests cover this).

Uses local test servers; no real DNS or network requests.
"""

from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import pytest

from apps.linkcheck.linkcheck import _HostState, make_check_fn
from threestate.result import State


# ------------------------------------------------------------------
# Local test servers
# ------------------------------------------------------------------


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_server(handler_class: type[BaseHTTPRequestHandler]) -> tuple[HTTPServer, int]:
    port = _free_port()
    server = HTTPServer(("127.0.0.1", port), handler_class)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, port


class _HonestHandler(BaseHTTPRequestHandler):
    """200 on /good; 404 elsewhere."""
    def do_GET(self):
        if self.path == "/good":
            body = b"good"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, fmt, *args):
        pass


class _RedirectToPrivateHandler(BaseHTTPRequestHandler):
    """
    /redirect -> 302 to http://192.168.1.1/secret (private address).
    /good     -> 200.
    anything else -> 404.
    """
    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "http://192.168.1.1/secret")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/good":
            body = b"good"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, fmt, *args):
        pass


@pytest.fixture(scope="module")
def honest_server():
    server, port = _start_server(_HonestHandler)
    yield port
    server.shutdown()


@pytest.fixture(scope="module")
def redirect_to_private_server():
    server, port = _start_server(_RedirectToPrivateHandler)
    yield port
    server.shutdown()


# ------------------------------------------------------------------
# Guard that blocks everything
# ------------------------------------------------------------------


def _block_all(url: str) -> str | None:
    return "address not allowed in the demo"


def _allow_all(url: str) -> str | None:
    return None


# ------------------------------------------------------------------
# Tests
# ------------------------------------------------------------------


class TestGuardRefusesUrl:
    def test_refused_url_is_cnv(self, honest_server):
        url = f"http://127.0.0.1:{honest_server}/good"
        host_states = {}
        check_fn = make_check_fn(host_states, url_guard=_block_all)
        item = check_fn(url)
        assert item.state is State.COULD_NOT_VERIFY

    def test_refused_url_reason_contains_guard_message(self, honest_server):
        url = f"http://127.0.0.1:{honest_server}/good"
        host_states = {}
        check_fn = make_check_fn(host_states, url_guard=_block_all)
        item = check_fn(url)
        assert "not allowed" in item.detail

    def test_refused_url_never_ok(self, honest_server):
        url = f"http://127.0.0.1:{honest_server}/good"
        host_states = {}
        check_fn = make_check_fn(host_states, url_guard=_block_all)
        item = check_fn(url)
        assert item.state is not State.OK

    def test_no_guard_still_works(self, honest_server):
        """With no guard, the existing behaviour is unchanged."""
        url = f"http://127.0.0.1:{honest_server}/good"
        host_states = {}
        check_fn = make_check_fn(host_states)
        item = check_fn(url)
        assert item.state is State.OK


class TestRedirectToPrivateRefused:
    def test_redirect_to_private_is_cnv(self, redirect_to_private_server):
        """A redirect that leads to a private address must be COULD_NOT_VERIFY."""
        url = f"http://127.0.0.1:{redirect_to_private_server}/redirect"

        def guard(u: str) -> str | None:
            # Only block private addresses, allow the local test server.
            import ipaddress, urllib.parse
            parsed = urllib.parse.urlparse(u)
            host = parsed.hostname or ""
            # Allow 127.x.x.x (local test server), block 192.168.x.x
            try:
                ip = ipaddress.ip_address(host)
                if ip.is_private and not ip.is_loopback:
                    return "address not allowed in the demo"
            except ValueError:
                pass
            return None

        host_states = {}
        check_fn = make_check_fn(host_states, url_guard=guard)
        item = check_fn(url)
        assert item.state is State.COULD_NOT_VERIFY
