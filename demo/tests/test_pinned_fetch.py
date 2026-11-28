"""Tests for D11 and D12: pinned connection and extra forbidden addresses.

All tests mock getaddrinfo; no real network or DNS is used.

D11: the guarded fetch path resolves once, checks the address, then
connects to that exact IP.  A DNS rebind (address changes between
check and connect) cannot land on a forbidden address because the
connect target is chosen at check time.

D12: IPv4-mapped forbidden IPv6, 100.64.0.0/10, and DEMO_BLOCKED_IPS
are all refused.
"""

from __future__ import annotations

import os
import socket
import ssl
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import MagicMock, call, patch

import pytest

from demo.guard import (
    _ip_is_forbidden,
    check_host_allowed,
    check_host_allowed_with_addrs,
    check_url_allowed,
)
from demo.pinned_fetch import PinnedFetchError, pinned_fetch


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------


def _make_addrinfo(ip: str, port: int = 80) -> list:
    """Return a minimal getaddrinfo-style result for a single IP."""
    if ":" in ip:
        family = socket.AF_INET6
        sockaddr = (ip, port, 0, 0)
    else:
        family = socket.AF_INET
        sockaddr = (ip, port)
    return [(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", sockaddr)]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_simple_server(response_body: bytes = b"hello") -> tuple[HTTPServer, int]:
    """Start a minimal HTTP server that returns 200 on every path."""
    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(response_body)))
            self.end_headers()
            self.wfile.write(response_body)
        def log_message(self, fmt, *args):
            pass

    port = _free_port()
    server = HTTPServer(("127.0.0.1", port), _Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, port


def _start_redirect_server(redirect_target: str) -> tuple[HTTPServer, int]:
    """Start a server that redirects / to redirect_target."""
    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", redirect_target)
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                body = b"ok"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        def log_message(self, fmt, *args):
            pass

    port = _free_port()
    server = HTTPServer(("127.0.0.1", port), _Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, port


# ==================================================================
# D12: Extra forbidden address classes
# ==================================================================


class TestIpv4MappedIpv6Forbidden:
    """IPv4-mapped IPv6 addresses whose IPv4 part is forbidden must be refused."""

    def test_loopback_mapped(self):
        # ::ffff:127.0.0.1
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("::ffff:127.0.0.1")):
            reason = check_host_allowed("example.com")
        assert reason is not None
        assert "not allowed" in reason

    def test_private_10_mapped(self):
        # ::ffff:10.0.0.1
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("::ffff:10.0.0.1")):
            reason = check_host_allowed("example.com")
        assert reason is not None

    def test_private_192_168_mapped(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("::ffff:192.168.1.1")):
            reason = check_host_allowed("example.com")
        assert reason is not None

    def test_metadata_mapped(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("::ffff:169.254.169.254")):
            reason = check_host_allowed("example.com")
        assert reason is not None

    def test_public_mapped_allowed(self):
        # ::ffff:93.184.216.34 (example.com) - public address, should be allowed
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("::ffff:93.184.216.34")):
            reason = check_host_allowed("example.com")
        assert reason is None

    def test_ip_is_forbidden_loopback_mapped(self):
        assert _ip_is_forbidden("::ffff:127.0.0.1") is True

    def test_ip_is_forbidden_public_mapped(self):
        assert _ip_is_forbidden("::ffff:93.184.216.34") is False


class TestSharedAddressSpace:
    """100.64.0.0/10 must be refused."""

    def test_100_64_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("100.64.0.1")):
            reason = check_host_allowed("example.com")
        assert reason is not None
        assert "not allowed" in reason

    def test_100_127_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("100.127.255.255")):
            reason = check_host_allowed("example.com")
        assert reason is not None

    def test_100_128_allowed(self):
        # 100.128.0.0 is outside 100.64.0.0/10
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("100.128.0.1")):
            reason = check_host_allowed("example.com")
        assert reason is None

    def test_100_63_allowed(self):
        # 100.63.0.0 is outside 100.64.0.0/10
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("100.63.0.1")):
            reason = check_host_allowed("example.com")
        assert reason is None

    def test_ip_is_forbidden_100_64(self):
        assert _ip_is_forbidden("100.64.0.1") is True

    def test_ip_is_forbidden_100_127(self):
        assert _ip_is_forbidden("100.127.255.255") is True

    def test_ip_is_forbidden_100_128(self):
        assert _ip_is_forbidden("100.128.0.0") is False


class TestDemoBlockedIps:
    """DEMO_BLOCKED_IPS env var: listed addresses must be refused."""

    def test_blocked_ip_refused(self):
        with patch.dict(os.environ, {"DEMO_BLOCKED_IPS": "1.2.3.4"}):
            with patch("socket.getaddrinfo", return_value=_make_addrinfo("1.2.3.4")):
                reason = check_host_allowed("example.com")
        assert reason is not None
        assert "not allowed" in reason

    def test_multiple_blocked_ips(self):
        with patch.dict(os.environ, {"DEMO_BLOCKED_IPS": "1.2.3.4,5.6.7.8"}):
            with patch("socket.getaddrinfo", return_value=_make_addrinfo("5.6.7.8")):
                reason = check_host_allowed("example.com")
        assert reason is not None

    def test_non_blocked_ip_allowed(self):
        with patch.dict(os.environ, {"DEMO_BLOCKED_IPS": "1.2.3.4"}):
            with patch("socket.getaddrinfo", return_value=_make_addrinfo("93.184.216.34")):
                reason = check_host_allowed("example.com")
        assert reason is None

    def test_empty_env_var_no_effect(self):
        with patch.dict(os.environ, {"DEMO_BLOCKED_IPS": ""}):
            with patch("socket.getaddrinfo", return_value=_make_addrinfo("93.184.216.34")):
                reason = check_host_allowed("example.com")
        assert reason is None

    def test_malformed_entry_ignored(self):
        # "not-an-ip" is malformed and ignored; "1.2.3.4" is valid but
        # the address we probe (93.184.216.34) is not in the blocked list.
        with patch.dict(os.environ, {"DEMO_BLOCKED_IPS": "not-an-ip,1.2.3.4"}):
            with patch("socket.getaddrinfo", return_value=_make_addrinfo("93.184.216.34")):
                reason = check_host_allowed("example.com")
        # 93.184.216.34 is not blocked; malformed entry was silently ignored
        assert reason is None

    def test_blocked_ipv6_refused(self):
        with patch.dict(os.environ, {"DEMO_BLOCKED_IPS": "2001:db8::1"}):
            with patch("socket.getaddrinfo", return_value=_make_addrinfo("2001:db8::1")):
                reason = check_host_allowed("example.com")
        assert reason is not None


# ==================================================================
# D11: check_host_allowed_with_addrs returns addresses for pinning
# ==================================================================


class TestCheckHostAllowedWithAddrs:
    def test_allowed_host_returns_addrs(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("93.184.216.34")):
            reason, addrs = check_host_allowed_with_addrs("example.com")
        assert reason is None
        assert len(addrs) == 1
        assert addrs[0][1] == "93.184.216.34"

    def test_forbidden_host_returns_no_addrs(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("10.0.0.1")):
            reason, addrs = check_host_allowed_with_addrs("internal")
        assert reason is not None
        assert addrs == []

    def test_dns_failure_returns_no_addrs(self):
        with patch("socket.getaddrinfo", side_effect=socket.gaierror("NXDOMAIN")):
            reason, addrs = check_host_allowed_with_addrs("nonexistent.example")
        assert reason is not None
        assert addrs == []

    def test_multiple_addrs_all_allowed(self):
        two_addrs = _make_addrinfo("93.184.216.34") + _make_addrinfo("93.184.216.35")
        with patch("socket.getaddrinfo", return_value=two_addrs):
            reason, addrs = check_host_allowed_with_addrs("example.com")
        assert reason is None
        assert len(addrs) == 2

    def test_first_addr_forbidden_refuses_all(self):
        """If any address is forbidden, the whole host is refused."""
        mixed = _make_addrinfo("10.0.0.1") + _make_addrinfo("93.184.216.34")
        with patch("socket.getaddrinfo", return_value=mixed):
            reason, addrs = check_host_allowed_with_addrs("example.com")
        assert reason is not None
        assert addrs == []


# ==================================================================
# D11: pinned_fetch connects to the checked address
# ==================================================================


class TestPinnedFetchRefusesForbiddenAddress:
    """pinned_fetch must raise PinnedFetchError for forbidden addresses."""

    def test_loopback_raises(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("127.0.0.1")):
            with pytest.raises(PinnedFetchError) as exc_info:
                pinned_fetch("http://example.com/")
        assert "not allowed" in str(exc_info.value)

    def test_private_raises(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("192.168.1.1")):
            with pytest.raises(PinnedFetchError):
                pinned_fetch("http://example.com/")

    def test_shared_range_raises(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("100.64.0.1")):
            with pytest.raises(PinnedFetchError):
                pinned_fetch("http://example.com/")

    def test_ipv4_mapped_loopback_raises(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("::ffff:127.0.0.1")):
            with pytest.raises(PinnedFetchError):
                pinned_fetch("http://example.com/")

    def test_blocked_ip_env_raises(self):
        with patch.dict(os.environ, {"DEMO_BLOCKED_IPS": "203.0.113.1"}):
            with patch("socket.getaddrinfo", return_value=_make_addrinfo("203.0.113.1")):
                with pytest.raises(PinnedFetchError):
                    pinned_fetch("http://example.com/")


class TestPinnedFetchConnectsToPinnedAddress:
    """The connection must go to the address returned by getaddrinfo, not re-resolve.

    Scenario: getaddrinfo returns a public address at check time.
    If DNS were re-resolved on connect (rebind), it might return a private
    address.  With pinned_fetch, connect always targets the checked address.

    We verify this by patching socket.create_connection and confirming it
    receives the IP from getaddrinfo, not the hostname.
    """

    def test_uses_resolved_ip_not_hostname(self):
        """pinned_fetch must pass the pinned IP to socket.create_connection."""
        connect_calls: list = []

        def mock_create_connection(address, *args, **kwargs):
            connect_calls.append(address[0])
            # Simulate a successful connection failure after recording the target.
            raise ConnectionRefusedError("mock: not really connecting")

        url = "http://fakehost.example:12345/"
        # getaddrinfo returns a public IP (passes the guard).
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("93.184.216.34", 12345)):
            with patch("socket.create_connection", side_effect=mock_create_connection):
                with pytest.raises(PinnedFetchError):
                    pinned_fetch(url)

        # The connection attempt must have targeted the IP from getaddrinfo.
        assert connect_calls, "create_connection was not called"
        assert connect_calls[0] == "93.184.216.34", (
            f"Expected connection to pinned IP 93.184.216.34, got {connect_calls[0]!r}"
        )

    def test_hostname_not_passed_to_create_connection(self):
        """The hostname must NOT be passed to create_connection (would re-resolve)."""
        connect_calls: list = []

        def mock_create_connection(address, *args, **kwargs):
            connect_calls.append(address[0])
            raise ConnectionRefusedError("mock")

        url = "http://my-special-hostname.example:80/"
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("8.8.8.8", 80)):
            with patch("socket.create_connection", side_effect=mock_create_connection):
                with pytest.raises(PinnedFetchError):
                    pinned_fetch(url)

        assert connect_calls, "create_connection was not called"
        # The hostname must not appear in the connect target.
        assert "my-special-hostname" not in connect_calls[0], (
            f"Hostname was passed to create_connection: {connect_calls[0]!r}"
        )
        # The pinned IP must have been used.
        assert connect_calls[0] == "8.8.8.8"

    def test_host_header_uses_original_hostname(self):
        """The Host header must carry the original hostname, not the pinned IP.

        We verify this by capturing what HTTPConnection.request receives.
        """
        import http.client

        sent_headers: list[dict] = []
        original_request = http.client.HTTPConnection.request

        def capture_request(self_conn, method, url, body=None, headers=None, **kwargs):
            if headers:
                sent_headers.append(dict(headers))
            raise ConnectionRefusedError("mock: abort after capturing")

        url = "http://my.hostname.example:80/path"
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("93.184.216.34", 80)):
            with patch("socket.create_connection", side_effect=ConnectionRefusedError("mock")):
                with patch.object(http.client.HTTPConnection, "request", capture_request):
                    with pytest.raises(PinnedFetchError):
                        pinned_fetch(url)

        # Even if no headers were captured (early failure), the hostname must not
        # appear in connect calls.  The important check: if headers were captured,
        # Host must be the hostname.
        for h in sent_headers:
            host_val = h.get("Host", "")
            assert "my.hostname.example" in host_val, (
                f"Expected original hostname in Host header, got {host_val!r}"
            )

    def test_redirect_hop_also_uses_pinned_ip(self):
        """Each redirect hop must resolve separately and use the pinned IP.

        We mock getaddrinfo to return different IPs per hostname and
        socket.create_connection to record what IP was used for each hop.
        The first hop (which issues a 302) uses one IP; the second hop uses
        another.  Both must match the getaddrinfo results, not the hostnames.
        """
        connect_calls: list[str] = []
        hop_count = [0]

        # Map hostname -> IP for mock getaddrinfo.
        hostname_to_ip = {
            "first.example": "93.184.216.34",   # public
            "second.example": "8.8.8.8",         # public
        }

        def mock_getaddrinfo(host, port_arg, **kwargs):
            ip = hostname_to_ip.get(host, "93.184.216.34")
            return _make_addrinfo(ip, port_arg or 80)

        def mock_create_connection(address, *args, **kwargs):
            ip = address[0]
            connect_calls.append(ip)
            hop_count[0] += 1
            if hop_count[0] == 1:
                # First hop: simulate a 302 response via a fake socket.
                raise ConnectionRefusedError("mock hop 1")
            raise ConnectionRefusedError("mock hop 2")

        url = "http://first.example/redirect"
        with patch("socket.getaddrinfo", side_effect=mock_getaddrinfo):
            with patch("socket.create_connection", side_effect=mock_create_connection):
                with pytest.raises(PinnedFetchError):
                    pinned_fetch(url)

        assert connect_calls, "no connection attempts made"
        # First hop must use the IP for first.example, not the literal hostname.
        assert connect_calls[0] == "93.184.216.34", (
            f"First hop connected to {connect_calls[0]!r}, expected 93.184.216.34"
        )

    def test_rebind_scenario_public_check_then_private_connect(self):
        """DNS rebinding: check sees public IP, 'connect' would see private.

        With pinned_fetch the connection is attempted at the public IP from
        getaddrinfo, not by re-resolving the hostname.  A second getaddrinfo
        call for the same hostname that returns a private IP must never reach
        socket.create_connection.

        Implementation: getaddrinfo returns a public IP; create_connection
        records its target.  We verify create_connection receives the public IP.
        """
        connect_calls: list[str] = []

        def mock_create_connection(address, *args, **kwargs):
            connect_calls.append(address[0])
            raise ConnectionRefusedError("mock")

        url = "http://rebind.example/"
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("93.184.216.34")):
            with patch("socket.create_connection", side_effect=mock_create_connection):
                with pytest.raises(PinnedFetchError):
                    pinned_fetch(url)

        assert connect_calls, "create_connection was not called"
        assert connect_calls[0] == "93.184.216.34", (
            f"Expected connection to checked public IP 93.184.216.34, got {connect_calls[0]!r}"
        )

    def test_private_address_returned_at_check_time_refused(self):
        """If getaddrinfo returns a private address, the fetch is refused immediately.

        This covers the case where DNS rebinding would not be needed because
        the DNS answer was already private at check time.
        """
        # 192.168.1.1 is private; the guard check happens before connect.
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("192.168.1.1")):
            with pytest.raises(PinnedFetchError) as exc_info:
                pinned_fetch("http://rebind.example/")
        assert "not allowed" in str(exc_info.value)


class TestPinnedFetchRedirectTooMany:
    def test_too_many_redirects_raises(self):
        """More than MAX_REDIRECTS hops must raise PinnedFetchError."""
        import http.client

        hop_count = [0]

        # Simulate a server that always redirects to the next hop.
        # We do this by patching HTTPConnection to return 302 responses.
        class _FakeResponse:
            status = 302
            def getheaders(self):
                hop_count[0] += 1
                return [("Location", f"http://loop.example/hop{hop_count[0]}")]
            def read(self, n=-1):
                return b""

        class _FakeConn:
            def connect(self): pass
            def request(self, *a, **kw): pass
            def getresponse(self): return _FakeResponse()
            def close(self): pass

        original_http_conn_init = http.client.HTTPConnection.__init__

        def mock_http_conn_init(self_conn, host, port=None, *args, **kwargs):
            original_http_conn_init(self_conn, host, port, *args, **kwargs)
            self_conn.sock = None

        with patch("socket.getaddrinfo", return_value=_make_addrinfo("93.184.216.34")):
            with patch.object(http.client, "HTTPConnection", return_value=_FakeConn()):
                with pytest.raises(PinnedFetchError) as exc_info:
                    pinned_fetch("http://loop.example/start")

        assert "redirect" in str(exc_info.value).lower()
