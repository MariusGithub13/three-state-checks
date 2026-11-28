"""guard.py: SSRF protection for the demo server.

check_url_allowed(url) resolves the host and returns a refusal reason
string if any resolved address is in a forbidden range, or None if the
URL is safe to request.

Forbidden ranges (D4, D12):
  - loopback                (127.0.0.0/8, ::1)
  - private                 (10/8, 172.16/12, 192.168/16, fc00::/7)
  - link-local              (169.254/16, fe80::/10)
  - multicast               (224.0.0.0/4, ff00::/8)
  - reserved / unspecified
  - cloud metadata          (169.254.169.254)
  - shared address space    (100.64.0.0/10)
  - IPv4-mapped IPv6        (::ffff:0:0/96) whose IPv4 part is forbidden
  - addresses in DEMO_BLOCKED_IPS (comma-separated env var)

check_host_allowed_with_addrs(host, port) also returns the list of
resolved addresses so the caller can pin the connection to them (D11).
"""

from __future__ import annotations

import ipaddress
import os
import socket
import urllib.parse

# Cloud metadata address - covered by link-local but checked explicitly.
_METADATA_IP = ipaddress.ip_address("169.254.169.254")

# Shared address space (RFC 6598) - not covered by is_private in Python < 3.11.
_SHARED_ADDRESS_SPACE = ipaddress.ip_network("100.64.0.0/10")


def _extra_blocked_ips() -> frozenset[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Return the set of addresses listed in DEMO_BLOCKED_IPS (env var)."""
    raw = os.environ.get("DEMO_BLOCKED_IPS", "")
    blocked: set[ipaddress.IPv4Address | ipaddress.IPv6Address] = set()
    for token in raw.split(","):
        token = token.strip()
        if token:
            try:
                blocked.add(ipaddress.ip_address(token))
            except ValueError:
                pass  # ignore malformed entries
    return frozenset(blocked)


def _ip_is_forbidden(addr: str) -> bool:
    """Return True if *addr* (a string IP) must not be contacted."""
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        # Not a valid IP address string; treat as forbidden to be safe.
        return True

    # Unwrap IPv4-mapped IPv6 addresses (::ffff:a.b.c.d) and check the
    # IPv4 part.  Python represents these as IPv6Address with ipv4_mapped.
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return _ip_is_forbidden(str(ip.ipv4_mapped))

    if ip == _METADATA_IP:
        return True

    if isinstance(ip, ipaddress.IPv4Address) and ip in _SHARED_ADDRESS_SPACE:
        return True

    if ip in _extra_blocked_ips():
        return True

    return (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def check_host_allowed(host: str, port: int | None = None) -> str | None:
    """Resolve *host* and return a refusal reason, or None if allowed.

    Parameters
    ----------
    host:
        Hostname or IP address string (no scheme, no port).
    port:
        Optional port hint passed to getaddrinfo; use None for default.

    Returns
    -------
    str | None
        A human-readable refusal reason, or None if all resolved
        addresses are publicly routable.
    """
    reason, _ = check_host_allowed_with_addrs(host, port)
    return reason


def check_host_allowed_with_addrs(
    host: str, port: int | None = None
) -> tuple[str | None, list[tuple[int, str]]]:
    """Resolve *host*, check every address, and return both a decision and the addresses.

    Returns
    -------
    (reason, addrs)
        reason  - None if all addresses are allowed; a refusal string otherwise.
        addrs   - list of (socket_family, ip_string) pairs from getaddrinfo,
                  in the order the OS returned them.  Empty on DNS failure.
    """
    try:
        results = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        return f"DNS resolution failed: {exc}", []

    if not results:
        return "host did not resolve to any address", []

    addrs: list[tuple[int, str]] = []
    for family, _type, _proto, _canon, sockaddr in results:
        addr = sockaddr[0]  # IPv4: (host, port); IPv6: (host, port, flow, scope)
        addrs.append((family, addr))
        if _ip_is_forbidden(addr):
            return "address not allowed in the demo", []

    return None, addrs


def check_url_allowed(url: str) -> str | None:
    """Resolve the host in *url* and return a refusal reason, or None if allowed.

    Parameters
    ----------
    url:
        A full URL string (must have a scheme and host).

    Returns
    -------
    str | None
        A refusal reason string, or None if the URL is safe to request.
    """
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:  # noqa: BLE001
        return "invalid URL"

    host = parsed.hostname
    if not host:
        return "URL has no host"

    port: int | None = parsed.port
    return check_host_allowed(host, port)


def check_url_allowed_with_addrs(
    url: str,
) -> tuple[str | None, list[tuple[int, str]]]:
    """Like check_url_allowed but also returns the resolved addresses.

    Returns
    -------
    (reason, addrs)
        reason - None if allowed; refusal string if not.
        addrs  - list of (socket_family, ip_string) pairs; empty on failure.
    """
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:  # noqa: BLE001
        return "invalid URL", []

    host = parsed.hostname
    if not host:
        return "URL has no host", []

    port: int | None = parsed.port
    return check_host_allowed_with_addrs(host, port)
