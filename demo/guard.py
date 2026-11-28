"""guard.py: SSRF protection for the demo server.

check_url_allowed(url) resolves the host and returns a refusal reason
string if any resolved address is in a forbidden range, or None if the
URL is safe to request.

Forbidden ranges (D4):
  - loopback          (127.0.0.0/8, ::1)
  - private           (10/8, 172.16/12, 192.168/16, fc00::/7)
  - link-local        (169.254/16, fe80::/10)
  - multicast         (224.0.0.0/4, ff00::/8)
  - reserved / unspecified
  - cloud metadata    (169.254.169.254)
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.parse

# Cloud metadata address - covered by link-local but checked explicitly.
_METADATA_IP = ipaddress.ip_address("169.254.169.254")


def _ip_is_forbidden(addr: str) -> bool:
    """Return True if *addr* (a string IP) must not be contacted."""
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        # Not a valid IP address string; treat as forbidden to be safe.
        return True

    if ip == _METADATA_IP:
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
    try:
        results = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        return f"DNS resolution failed: {exc}"

    if not results:
        return "host did not resolve to any address"

    for _family, _type, _proto, _canon, sockaddr in results:
        addr = sockaddr[0]  # IPv4: (host, port); IPv6: (host, port, flow, scope)
        if _ip_is_forbidden(addr):
            return "address not allowed in the demo"

    return None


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
