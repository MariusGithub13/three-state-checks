"""Tests for demo/guard.py.

All tests mock socket.getaddrinfo; no real DNS requests are made.
"""

from __future__ import annotations

import socket
from unittest.mock import patch

import pytest

from demo.guard import check_host_allowed, check_url_allowed


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _make_addrinfo(ip: str) -> list:
    """Return a minimal getaddrinfo-style result for a given IP."""
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    # Format: (family, type, proto, canonname, sockaddr)
    # IPv4 sockaddr: (host, port)
    # IPv6 sockaddr: (host, port, flowinfo, scope_id)
    if family == socket.AF_INET:
        sockaddr = (ip, 80)
    else:
        sockaddr = (ip, 80, 0, 0)
    return [(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", sockaddr)]


# ------------------------------------------------------------------
# Task 1: forbidden addresses
# ------------------------------------------------------------------


class TestLoopback:
    def test_ipv4_loopback_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("127.0.0.1")):
            reason = check_host_allowed("localhost")
        assert reason is not None
        assert "not allowed" in reason

    def test_ipv4_loopback_other(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("127.0.0.2")):
            reason = check_host_allowed("localhost")
        assert reason is not None

    def test_ipv6_loopback_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("::1")):
            reason = check_host_allowed("localhost6")
        assert reason is not None
        assert "not allowed" in reason


class TestPrivateRanges:
    def test_10_8_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("10.0.0.1")):
            reason = check_host_allowed("internal")
        assert reason is not None

    def test_10_255_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("10.255.255.255")):
            reason = check_host_allowed("internal")
        assert reason is not None

    def test_172_16_12_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("172.16.0.1")):
            reason = check_host_allowed("internal")
        assert reason is not None

    def test_172_31_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("172.31.255.255")):
            reason = check_host_allowed("internal")
        assert reason is not None

    def test_192_168_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("192.168.1.1")):
            reason = check_host_allowed("internal")
        assert reason is not None

    def test_fc00_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("fc00::1")):
            reason = check_host_allowed("internal6")
        assert reason is not None

    def test_fd_prefix_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("fd12:3456:789a::1")):
            reason = check_host_allowed("internal6")
        assert reason is not None


class TestLinkLocal:
    def test_169_254_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("169.254.0.1")):
            reason = check_host_allowed("link-local")
        assert reason is not None

    def test_metadata_ip_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("169.254.169.254")):
            reason = check_host_allowed("metadata")
        assert reason is not None
        assert "not allowed" in reason

    def test_fe80_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("fe80::1")):
            reason = check_host_allowed("link-local6")
        assert reason is not None


class TestMulticast:
    def test_ipv4_multicast_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("224.0.0.1")):
            reason = check_host_allowed("mcast")
        assert reason is not None

    def test_ipv6_multicast_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("ff02::1")):
            reason = check_host_allowed("mcast6")
        assert reason is not None


class TestPublicAddresses:
    def test_public_ipv4_allowed(self):
        # 93.184.216.34 is example.com
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("93.184.216.34")):
            reason = check_host_allowed("example.com")
        assert reason is None

    def test_another_public_allowed(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("8.8.8.8")):
            reason = check_host_allowed("dns.google")
        assert reason is None

    def test_public_ipv6_allowed(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("2001:4860:4860::8888")):
            reason = check_host_allowed("dns.google6")
        assert reason is None


class TestHostnameResolvesToPrivate:
    def test_hostname_resolving_to_private_refused(self):
        """A hostname that resolves to a private address must be refused."""
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("192.168.0.100")):
            reason = check_host_allowed("internal.corp")
        assert reason is not None
        assert "not allowed" in reason

    def test_hostname_resolving_to_loopback_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("127.0.0.1")):
            reason = check_host_allowed("myapp.local")
        assert reason is not None


class TestDnsFailure:
    def test_dns_failure_refused(self):
        with patch("socket.getaddrinfo", side_effect=socket.gaierror("NXDOMAIN")):
            reason = check_host_allowed("nonexistent.example")
        assert reason is not None
        assert "DNS" in reason or "resolution" in reason.lower()


# ------------------------------------------------------------------
# check_url_allowed: full URL interface
# ------------------------------------------------------------------


class TestCheckUrlAllowed:
    def test_private_url_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("10.0.0.1")):
            reason = check_url_allowed("http://internal/path")
        assert reason is not None

    def test_public_url_allowed(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("93.184.216.34")):
            reason = check_url_allowed("https://example.com/path")
        assert reason is None

    def test_url_with_no_host_refused(self):
        reason = check_url_allowed("not-a-url")
        assert reason is not None

    def test_metadata_url_refused(self):
        with patch("socket.getaddrinfo", return_value=_make_addrinfo("169.254.169.254")):
            reason = check_url_allowed("http://169.254.169.254/latest/meta-data/")
        assert reason is not None
