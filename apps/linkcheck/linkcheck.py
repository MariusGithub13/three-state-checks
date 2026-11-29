"""linkcheck: check a list of URLs using the three-state core.

Usage:
    python -m apps.linkcheck URLS.txt

Each non-empty, non-comment line in the file is treated as one URL to check.
Before trusting any 2xx answer from a host, a deliberate nonsense path is
requested from that host (once per host per run). A host that answers 2xx to
nonsense is untrustworthy; every 2xx from it is COULD_NOT_VERIFY.

Exit codes: 0 = OK, 1 = PROBLEM, 2 = COULD NOT VERIFY.
"""

from __future__ import annotations

import os
import random
import string
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable

from threestate.control import ControlVerdict, evaluate
from threestate.report import exit_code, print_report
from threestate.result import Item, Result, State
from threestate.runner import run

# ------------------------------------------------------------------
# Constants
# ------------------------------------------------------------------

USER_AGENT = "three-state-checks/linkcheck (+https://github.com/example/three-state-checks)"
MAX_REDIRECTS = 5
REQUEST_TIMEOUT = 10.0  # seconds per HTTP request
POLITE_DELAY = 0.5  # seconds between requests to the same host
NONSENSE_LENGTH = 24  # minimum length of the random nonsense path segment

# ------------------------------------------------------------------
# HTTP helpers
# ------------------------------------------------------------------


@dataclass
class _Response:
    """Minimal probe result used with threestate.control."""

    status: int
    body_length: int
    is_error: bool = False
    final_url: str = ""


_ERROR_RESPONSE = _Response(status=0, body_length=0, is_error=True)


class _GuardedDenied(Exception):
    """Raised by the redirect handler when a redirect target is denied by the guard."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _fetch(
    url: str,
    timeout: float = REQUEST_TIMEOUT,
    url_guard: Callable[[str], str | None] | None = None,
) -> _Response:
    """Fetch *url*, following up to MAX_REDIRECTS redirects.

    Parameters
    ----------
    url_guard:
        Optional guard applied to every redirect target before following it.
        If it returns a non-None reason, the fetch stops with _ERROR_RESPONSE.

    Returns a _Response. Never raises; network errors become _ERROR_RESPONSE.
    """
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    # urllib follows redirects automatically; cap at MAX_REDIRECTS by
    # temporarily replacing the redirect handler.
    redirect_count = [0]

    class _LimitedRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
            redirect_count[0] += 1
            if redirect_count[0] > MAX_REDIRECTS:
                raise urllib.error.HTTPError(
                    newurl, code, f"Too many redirects (>{MAX_REDIRECTS})", headers, fp
                )
            if url_guard is not None:
                reason = url_guard(newurl)
                if reason is not None:
                    raise _GuardedDenied(reason)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    opener = urllib.request.build_opener(_LimitedRedirect)
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = resp.read()
            return _Response(
                status=resp.status,
                body_length=len(body),
                final_url=resp.url,
            )
    except _GuardedDenied:
        return _ERROR_RESPONSE
    except urllib.error.HTTPError as exc:
        # If we raised the error ourselves due to too many redirects,
        # treat it as a network-level failure (COULD_NOT_VERIFY), not a
        # broken-link finding.
        if redirect_count[0] > MAX_REDIRECTS:
            return _ERROR_RESPONSE
        return _Response(
            status=exc.code,
            body_length=0,
            final_url=url,
        )
    except Exception:  # noqa: BLE001
        return _ERROR_RESPONSE


def _pinned_fetch(
    url: str,
    self_hosts: frozenset[str] | None = None,
    own_port: int | None = None,
) -> _Response:
    """Fetch *url* using the DNS-pinning guarded fetch (D11).

    Resolves once per hop, checks addresses, connects to the pinned IP.
    When *self_hosts* is provided and the URL hostname is in that set,
    the connection goes to 127.0.0.1:*own_port* without a DNS check (D14).
    Never raises; network/guard errors become _ERROR_RESPONSE.
    """
    try:
        from demo.pinned_fetch import pinned_fetch, PinnedFetchError

        resp = pinned_fetch(url, self_hosts=self_hosts, own_port=own_port)
        return _Response(
            status=resp.status,
            body_length=resp.body_length,
            final_url=resp.final_url,
        )
    except Exception:  # noqa: BLE001
        return _ERROR_RESPONSE


def _nonsense_url(base_url: str) -> str:
    """Return a URL on the same host with a random 24+ character path."""
    parsed = urllib.parse.urlparse(base_url)
    segment = "".join(
        random.choices(string.ascii_lowercase + string.digits, k=NONSENSE_LENGTH)
    )
    nonsense_path = f"/{segment}"
    return urllib.parse.urlunparse(
        (parsed.scheme, parsed.netloc, nonsense_path, "", "", "")
    )


def _host(url: str) -> str:
    """Return the netloc (host[:port]) for *url*."""
    return urllib.parse.urlparse(url).netloc


# ------------------------------------------------------------------
# Per-host control cache and polite delay
# ------------------------------------------------------------------


class _HostState:
    """Tracks the control verdict and last-request time for one host."""

    def __init__(
        self,
        url_guard: Callable[[str], str | None] | None = None,
        self_hosts: frozenset[str] | None = None,
        own_port: int | None = None,
    ) -> None:
        self._control_verdict: ControlVerdict | None = None
        self._control_response: _Response | None = None
        self._last_request_time: float = 0.0
        self._url_guard = url_guard
        self._self_hosts = self_hosts
        self._own_port = own_port
        # When a guard is active, use pinned fetch (D11) instead of plain urllib.
        self._use_pinned = url_guard is not None

    def _polite_wait(self) -> None:
        elapsed = time.monotonic() - self._last_request_time
        if elapsed < POLITE_DELAY:
            time.sleep(POLITE_DELAY - elapsed)
        self._last_request_time = time.monotonic()

    def fetch(self, url: str) -> _Response:
        """Fetch *url*, honouring the polite delay for this host."""
        self._polite_wait()
        if self._use_pinned:
            return _pinned_fetch(url, self_hosts=self._self_hosts, own_port=self._own_port)
        return _fetch(url, url_guard=self._url_guard)

    def _is_self_host_url(self, url: str) -> bool:
        """Return True when *url* targets a self-host on the correct port."""
        if not self._self_hosts:
            return False
        try:
            parsed = urllib.parse.urlparse(url)
        except Exception:
            return False
        hostname = parsed.hostname
        if hostname not in self._self_hosts:
            return False
        if self._own_port is None:
            return False
        scheme = (parsed.scheme or "").lower()
        scheme_default = 443 if scheme == "https" else 80
        url_port = parsed.port
        if url_port is None or url_port == scheme_default:
            return True
        return url_port == self._own_port

    def control_verdict(self, sample_url: str) -> ControlVerdict:
        """Return the cached (or freshly computed) control verdict for this host."""
        if self._control_verdict is not None:
            return self._control_verdict
        nonsense = _nonsense_url(sample_url)
        # Apply the guard to the nonsense URL before fetching it.
        # Skip the guard for self-host URLs (D14): same bypass logic as check_url.
        if self._url_guard is not None and not self._is_self_host_url(nonsense):
            reason = self._url_guard(nonsense)
            if reason is not None:
                self._control_verdict = ControlVerdict.INCONCLUSIVE
                return self._control_verdict
        self._polite_wait()
        if self._use_pinned:
            control_resp = _pinned_fetch(
                nonsense, self_hosts=self._self_hosts, own_port=self._own_port
            )
        else:
            control_resp = _fetch(nonsense, url_guard=self._url_guard)
        # We pass a fake "real" probe that always looks like a 200 OK; the
        # control.evaluate function only looks at the control probe to decide
        # trustworthiness.
        from threestate.control import evaluate as _evaluate

        fake_real = _Response(status=200, body_length=0)
        result = _evaluate(fake_real, control_resp)
        self._control_verdict = result.verdict
        self._control_response = control_resp
        return self._control_verdict


# ------------------------------------------------------------------
# URL input parsing
# ------------------------------------------------------------------


def parse_urls(path: str) -> list[str]:
    """Read *path* and return one URL per non-blank, non-comment line."""
    urls: list[str] = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                urls.append(stripped)
    return urls


# ------------------------------------------------------------------
# Main check logic
# ------------------------------------------------------------------


def make_check_fn(
    host_states: dict[str, _HostState],
    url_guard: Callable[[str], str | None] | None = None,
    self_hosts: frozenset[str] | None = None,
    own_port: int | None = None,
) -> Callable[[str], Item]:
    """Return a check_fn that closes over *host_states* for caching.

    Parameters
    ----------
    host_states:
        Shared per-host state cache.
    url_guard:
        Optional callable that receives a URL and returns a refusal reason
        string if the URL must not be contacted, or None if it is allowed.
        When provided, it is called before the control probe, before the
        real fetch, and would be called on any redirect target if redirect
        logic is extended in future.  A refused URL is returned as
        COULD_NOT_VERIFY with the guard's reason.
    self_hosts:
        Optional frozenset of hostnames that the demo server considers its
        own (D14).  Requests to these hosts bypass the DNS guard and connect
        to 127.0.0.1:*own_port* over plain HTTP.
    own_port:
        The port the demo server listens on, used with *self_hosts*.
    """

    def _is_self_host_url(url: str) -> bool:
        """Return True if *url* targets a self-host on the correct port.

        A URL whose hostname is in *self_hosts* and whose port is either
        absent, the scheme default (80 for http, 443 for https), or equal
        to *own_port* skips the DNS guard and uses the self-host bypass path.
        Any URL with the self-host name on a different port stays refused.
        """
        if not self_hosts:
            return False
        try:
            parsed = urllib.parse.urlparse(url)
        except Exception:
            return False
        hostname = parsed.hostname
        if hostname not in self_hosts:
            return False
        if own_port is None:
            return False
        scheme = (parsed.scheme or "").lower()
        scheme_default = 443 if scheme == "https" else 80
        url_port = parsed.port  # None when absent
        if url_port is None or url_port == scheme_default:
            # No explicit port or the scheme default: allow bypass.
            return True
        # Explicit non-default port: only allow if it matches own_port.
        return url_port == own_port

    def check_url(url: str) -> Item:
        # D14: self-host bypass must run before the DNS guard so that a
        # self-host whose public IP is in DEMO_BLOCKED_IPS is not refused.
        # Only skip the guard when the port is the scheme default (or
        # absent) or matches own_port; any other port stays refused.
        skip_guard = _is_self_host_url(url)

        # Apply the SSRF guard before any network contact (skipped for
        # validated self-host URLs).
        if url_guard is not None and not skip_guard:
            reason = url_guard(url)
            if reason is not None:
                return Item(
                    id=url,
                    state=State.COULD_NOT_VERIFY,
                    detail=reason,
                )

        h = _host(url)
        if h not in host_states:
            host_states[h] = _HostState(
                url_guard=url_guard,
                self_hosts=self_hosts,
                own_port=own_port,
            )
        state = host_states[h]

        # Ensure we have a control verdict before fetching the real URL.
        verdict = state.control_verdict(url)

        if verdict is ControlVerdict.UNTRUSTWORTHY:
            # Host answers 200 to nonsense; skip the real fetch entirely.
            return Item(
                id=url,
                state=State.COULD_NOT_VERIFY,
                detail="host answers 200 to nonsense",
            )

        if verdict is ControlVerdict.INCONCLUSIVE:
            # Control probe failed; we cannot trust anything from this host.
            return Item(
                id=url,
                state=State.COULD_NOT_VERIFY,
                detail="control probe inconclusive",
            )

        # Host is TRUSTWORTHY - fetch the real URL.
        resp = state.fetch(url)

        if resp.is_error:
            return Item(
                id=url,
                state=State.COULD_NOT_VERIFY,
                detail="request failed (timeout, DNS, TLS, or connection error)",
            )

        if 200 <= resp.status < 300:
            return Item(id=url, state=State.OK)

        # 4xx or 5xx on a trusted host is a PROBLEM.
        final = resp.final_url
        if final and final != url:
            detail = f"HTTP {resp.status} (final URL: {final})"
        else:
            detail = f"HTTP {resp.status}"
        return Item(id=url, state=State.PROBLEM, detail=detail)

    return check_url


def check_urls(
    urls: list[str],
    url_guard: Callable[[str], str | None] | None = None,
    item_timeout: float = REQUEST_TIMEOUT * 3,
) -> Result:
    """Check *urls* with a fresh per-host cache and return one Result.

    Public entry point for callers other than the CLI (the MCP server).
    *url_guard* is passed to make_check_fn unchanged; when given, every
    URL, control probe and redirect hop goes through it.
    """
    host_states: dict[str, _HostState] = {}
    check_fn = make_check_fn(host_states, url_guard=url_guard)
    return run(urls, check_fn, timeout=item_timeout)


# ------------------------------------------------------------------
# CLI entry point
# ------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """Run linkcheck and return an exit code."""
    if argv is None:
        argv = sys.argv[1:]

    if len(argv) != 1:
        print("Usage: python -m apps.linkcheck URLS.txt", file=sys.stderr)
        return 2

    urls_file = argv[0]
    try:
        urls = parse_urls(urls_file)
    except OSError as exc:
        print(f"Cannot read {urls_file!r}: {exc}", file=sys.stderr)
        return 2

    if not urls:
        print("No URLs to check.", file=sys.stderr)
        return 2

    host_states: dict[str, _HostState] = {}
    check_fn = make_check_fn(host_states)

    result = run(urls, check_fn, timeout=REQUEST_TIMEOUT * 3)
    print_report(result)
    return exit_code(result)


if __name__ == "__main__":
    sys.exit(main())
