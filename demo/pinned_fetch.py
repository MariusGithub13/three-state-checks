"""pinned_fetch.py: DNS-rebinding-safe HTTP/HTTPS fetch for the demo.

For each request (the first URL, every redirect hop, and the nonsense
control probe), this module:

1. Resolves the host with getaddrinfo.
2. Checks every resolved address through the guard (D4, D12).
3. Opens a TCP connection directly to the first allowed address
   (bypassing OS DNS on connect), so a changed DNS answer between
   check and connect cannot smuggle in a forbidden address (D11).
4. For HTTPS: sets the TLS server_hostname to the original hostname
   so the Host header, SNI, and certificate verification all use the
   correct name, not the raw IP.

D14 (self-host bypass): when the target hostname is in the self_hosts
set passed to pinned_fetch, the DNS check is skipped entirely and the
connection goes to 127.0.0.1 on the server's own port over plain HTTP,
with the Host header kept as the original hostname.  Any URL that uses
the self-host name but a different port is refused.

Usage::

    from demo.pinned_fetch import pinned_fetch, PinnedFetchError

    try:
        response = pinned_fetch("https://example.com/path")
    except PinnedFetchError as exc:
        # address not allowed, or network error
        ...
"""

from __future__ import annotations

import http.client
import socket
import ssl
import urllib.parse
from typing import NamedTuple

from demo.guard import check_host_allowed_with_addrs

# Maximum redirects to follow before giving up.
MAX_REDIRECTS = 5

# Seconds for connect + read per hop.
REQUEST_TIMEOUT = 10.0

# Maximum bytes read from the response body (we only need status + length).
MAX_BODY_READ = 1024 * 1024  # 1 MB

_REDIRECT_STATUSES = {301, 302, 303, 307, 308}


class PinnedFetchError(Exception):
    """Raised when a fetch is refused (address not allowed) or fails."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class PinnedResponse(NamedTuple):
    status: int
    body_length: int
    final_url: str


def _make_ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    # Enforce certificate verification and hostname checking.
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def _connect_http(ip: str, port: int, timeout: float) -> http.client.HTTPConnection:
    """Open an HTTP connection to the pinned *ip*:*port*."""
    conn = http.client.HTTPConnection(ip, port, timeout=timeout)
    conn.connect()
    return conn


def _connect_https(
    ip: str,
    port: int,
    hostname: str,
    timeout: float,
    ssl_context: ssl.SSLContext,
) -> http.client.HTTPSConnection:
    """Open an HTTPS connection to pinned *ip* but verify TLS against *hostname*."""
    # We pass the IP as the host so the TCP connection goes to the pinned
    # address.  We override check_hostname after wrapping so the TLS layer
    # still verifies the certificate against the original hostname.
    raw_sock = socket.create_connection((ip, port), timeout=timeout)
    tls_sock = ssl_context.wrap_socket(raw_sock, server_hostname=hostname)
    conn = http.client.HTTPSConnection(ip, port, timeout=timeout)
    # Replace the internal socket with our already-connected TLS socket.
    conn.sock = tls_sock
    return conn


def _resolve_and_check(
    hostname: str,
    port: int,
) -> str:
    """Resolve *hostname*, verify every address, return the first allowed IP.

    Raises PinnedFetchError if any address is forbidden or DNS fails.
    """
    reason, addrs = check_host_allowed_with_addrs(hostname, port)
    if reason is not None:
        raise PinnedFetchError(reason)
    if not addrs:
        raise PinnedFetchError("host did not resolve to any address")
    # addrs is non-empty and all addresses passed the guard.
    # Use the first address the OS returned.
    _family, ip = addrs[0]
    return ip


def _fetch_one(
    url: str,
    ssl_context: ssl.SSLContext,
    extra_headers: dict[str, str] | None = None,
    self_hosts: frozenset[str] | None = None,
    own_port: int | None = None,
) -> tuple[int, int, str, dict[str, str]]:
    """Fetch *url* once (no redirect following).

    Returns (status, body_length, final_url, response_headers).
    Raises PinnedFetchError on guard refusal or network error.

    When *self_hosts* is provided and the URL's hostname is in that set,
    the DNS check is skipped and the connection goes to 127.0.0.1 on
    *own_port* over plain HTTP (D14).  A URL using the self-host name but
    a different port is refused immediately.
    """
    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower()
    hostname = parsed.hostname
    if not hostname:
        raise PinnedFetchError("URL has no host")

    # Default ports.
    if parsed.port is not None:
        port = parsed.port
    elif scheme == "https":
        port = 443
    else:
        port = 80

    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    headers = {"Host": parsed.netloc, "User-Agent": "three-state-checks/demo"}
    if extra_headers:
        headers.update(extra_headers)

    # --- D14: self-host bypass ---
    if self_hosts and hostname in self_hosts:
        if own_port is None:
            raise PinnedFetchError("self-host bypass: own_port not configured")
        # A URL with no explicit port or the scheme default port is treated
        # as targeting the self-host: route to 127.0.0.1:own_port.
        # Any URL that explicitly names a different port is refused (closes
        # the attack where an adversary crafts https://self-host:22/...).
        scheme_default = 443 if scheme == "https" else 80
        if parsed.port is None or parsed.port == scheme_default:
            # No explicit non-default port: use own_port.
            target_port = own_port
        elif port == own_port:
            target_port = own_port
        else:
            raise PinnedFetchError(
                f"self-host name used with wrong port {port} (own port is {own_port})"
            )
        try:
            conn = _connect_http("127.0.0.1", target_port, REQUEST_TIMEOUT)
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            status = resp.status
            body = resp.read(MAX_BODY_READ)
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            conn.close()
        except PinnedFetchError:
            raise
        except Exception as exc:
            raise PinnedFetchError(f"connection error: {exc}") from exc
        return status, len(body), url, resp_headers

    # --- D11: resolve once, check, pin ---
    pinned_ip = _resolve_and_check(hostname, port)

    try:
        if scheme == "https":
            conn = _connect_https(pinned_ip, port, hostname, REQUEST_TIMEOUT, ssl_context)
        else:
            conn = _connect_http(pinned_ip, port, REQUEST_TIMEOUT)

        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()
        status = resp.status
        body = resp.read(MAX_BODY_READ)
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        conn.close()
    except PinnedFetchError:
        raise
    except Exception as exc:
        raise PinnedFetchError(f"connection error: {exc}") from exc

    return status, len(body), url, resp_headers


def pinned_fetch(
    url: str,
    extra_headers: dict[str, str] | None = None,
    self_hosts: frozenset[str] | None = None,
    own_port: int | None = None,
) -> PinnedResponse:
    """Fetch *url*, following redirects, with address pinning on every hop.

    Each hop:
    - resolves the host
    - checks all addresses against the guard
    - connects to the pinned address
    - keeps Host header and TLS SNI set to the original hostname

    When *self_hosts* is provided and the URL's hostname is in that set,
    the DNS check is skipped and the connection goes to 127.0.0.1 on
    *own_port* over plain HTTP, keeping the Host header (D14).

    Raises PinnedFetchError if any hop is refused or fails.
    Returns PinnedResponse(status, body_length, final_url) on success.
    """
    ssl_context = _make_ssl_context()
    current_url = url
    redirects_left = MAX_REDIRECTS

    while True:
        status, body_length, final_url, resp_headers = _fetch_one(
            current_url, ssl_context, extra_headers,
            self_hosts=self_hosts, own_port=own_port,
        )

        if status in _REDIRECT_STATUSES and redirects_left > 0:
            location = resp_headers.get("location", "")
            if not location:
                # No Location header; treat as final response.
                return PinnedResponse(status=status, body_length=body_length, final_url=current_url)
            # Resolve relative redirects against the current URL.
            next_url = urllib.parse.urljoin(current_url, location)
            current_url = next_url
            redirects_left -= 1
            continue

        if status in _REDIRECT_STATUSES and redirects_left == 0:
            raise PinnedFetchError(f"too many redirects (>{MAX_REDIRECTS})")

        return PinnedResponse(status=status, body_length=body_length, final_url=current_url)
