"""server.py: demo web server for three-state checks.

Routes
------
GET  /                   - main page with two forms
POST /links              - run linkcheck on submitted URLs
POST /pdf                - run pdfcheck on uploaded PDF
GET  /always-200/<path>  - always returns 200 (shows COULD_NOT_VERIFY in demo)
GET  /samples/text.pdf   - sample PDF with text on every page
GET  /samples/scanned.pdf- sample PDF with one image-only page
GET  /healthz            - health check
*    any other           - 404

Security
--------
- Link input: max 10 URLs, only http/https, max 500 chars each (D3).
- SSRF guard: every URL and redirect target is checked against private
  ranges before connection (D4).
- Link run: 60-second total timeout (D5).
- PDF upload: max 5 MB, must start with %PDF-, term 1-100 chars (D6).
  Temp file is always deleted after the check.
- Rate limit: 20 runs per IP per hour (D7). X-Forwarded-For trusted
  only when the direct peer matches DEMO_TRUSTED_PROXIES (default 127.0.0.1).
  When trusted, the client IP is the last entry in X-Forwarded-For (D13).
- All output HTML-escaped before display.
"""

from __future__ import annotations

import html
import io
import ipaddress
import os
import tempfile
import threading
import urllib.parse
from email import message_from_bytes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import NamedTuple

from demo.guard import check_url_allowed
from demo.limits import RateLimiter
from demo.samples import make_sample_scanned_pdf, make_sample_text_pdf

# ------------------------------------------------------------------
# Constants
# ------------------------------------------------------------------

MAX_LINKS = 10
MAX_URL_LEN = 500
MAX_PDF_BYTES = 5 * 1024 * 1024  # 5 MB
PDF_MAGIC = b"%PDF-"
MIN_TERM_LEN = 1
MAX_TERM_LEN = 100
LINK_RUN_TIMEOUT = 60.0  # seconds total for a link run
ALWAYS_200_BODY = b"This path always returns 200 (demo of COULD NOT VERIFY)."
GITHUB_URL = "https://github.com/example/three-state-checks"


def _load_self_hosts() -> frozenset[str]:
    """Parse DEMO_SELF_HOSTS into a frozenset of hostnames.

    The env var is a comma-separated list of hostnames.  Default: empty.
    """
    raw = os.environ.get("DEMO_SELF_HOSTS", "")
    hosts: set[str] = set()
    for entry in raw.split(","):
        entry = entry.strip().lower()
        if entry:
            hosts.add(entry)
    return frozenset(hosts)


def _first_self_host() -> str | None:
    """Return the first entry from DEMO_SELF_HOSTS, or None if unset."""
    raw = os.environ.get("DEMO_SELF_HOSTS", "")
    for entry in raw.split(","):
        entry = entry.strip()
        if entry:
            return entry
    return None

# Rate limiter: 20 runs per IP per hour (D7).
_RATE_LIMITER = RateLimiter(max_runs=20, window_seconds=3600)

# Cache the sample PDFs so they are only generated once.
_SAMPLE_TEXT_PDF: bytes | None = None
_SAMPLE_SCANNED_PDF: bytes | None = None
_SAMPLE_LOCK = threading.Lock()


def _get_sample_text_pdf() -> bytes:
    global _SAMPLE_TEXT_PDF
    with _SAMPLE_LOCK:
        if _SAMPLE_TEXT_PDF is None:
            _SAMPLE_TEXT_PDF = make_sample_text_pdf()
        return _SAMPLE_TEXT_PDF


def _get_sample_scanned_pdf() -> bytes:
    global _SAMPLE_SCANNED_PDF
    with _SAMPLE_LOCK:
        if _SAMPLE_SCANNED_PDF is None:
            _SAMPLE_SCANNED_PDF = make_sample_scanned_pdf()
        return _SAMPLE_SCANNED_PDF


# ------------------------------------------------------------------
# HTML template
# ------------------------------------------------------------------

_PAGE_TEMPLATE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Three-State Checks Demo</title>
<style>
  *, *::before, *::after {{ box-sizing: border-box; }}
  body {{
    font-family: system-ui, sans-serif;
    font-size: 18px;
    line-height: 1.6;
    color: #1a1a1a;
    background: #fff;
    max-width: 800px;
    margin: 0 auto;
    padding: 2rem 1rem;
  }}
  h1 {{ font-size: 1.8rem; margin-bottom: 0.25rem; }}
  h2 {{ font-size: 1.3rem; margin-top: 2rem; }}
  a {{ color: #005ea2; }}
  label {{ display: block; font-weight: 600; margin-bottom: 0.4rem; }}
  textarea, input[type="text"], input[type="file"] {{
    width: 100%;
    font-size: 1rem;
    padding: 0.5rem;
    border: 1px solid #767676;
    border-radius: 4px;
    margin-bottom: 0.75rem;
  }}
  button {{
    background: #005ea2;
    color: #fff;
    font-size: 1rem;
    padding: 0.5rem 1.25rem;
    border: none;
    border-radius: 4px;
    cursor: pointer;
    margin-right: 0.5rem;
  }}
  button:hover {{ background: #004880; }}
  button.secondary {{
    background: #71767b;
  }}
  button.secondary:hover {{ background: #565c65; }}
  pre {{
    background: #f4f4f4;
    border: 1px solid #ddd;
    padding: 1rem;
    overflow-x: auto;
    font-size: 0.95rem;
    white-space: pre-wrap;
    word-wrap: break-word;
  }}
  .verdict-ok    {{ color: #168038; font-weight: 700; }}
  .verdict-prob  {{ color: #b50909; font-weight: 700; }}
  .verdict-cnv   {{ color: #7a4a00; font-weight: 700; }}
  .error-msg {{ color: #b50909; }}
  .note {{ font-size: 0.9rem; color: #565c65; }}
  .exit-code {{ font-weight: 600; margin-bottom: 0.5rem; }}
  hr {{ border: none; border-top: 1px solid #ddd; margin: 2rem 0; }}
</style>
</head>
<body>
<h1>Three-State Checks Demo</h1>
<p><a href="{github_url}">Source on GitHub</a></p>
<p class="note">
  This page runs <strong>linkcheck</strong> and <strong>pdfcheck</strong>
  on our server and shows their report exactly as the command line prints it.
  No data is kept. Uploaded PDFs are deleted immediately
  after the check ends.
</p>

<hr>

<h2>Check links</h2>
<form method="post" action="/links">
  <label for="urls">URLs (one per line, max {max_links}, http/https only, max {max_url_len} chars each)</label>
  <textarea id="urls" name="urls" rows="6" cols="60">{prefill_urls}</textarea>
  <div>
    <button type="submit">Check links</button>
    <button type="button" class="secondary" onclick="fillExample()">Fill example links</button>
  </div>
</form>

<hr>

<h2>Search a PDF</h2>
<p class="note">
  Upload a PDF (max 5 MB) and enter a search term. The file is written to a
  temporary directory and deleted as soon as the check ends.
  Sample PDFs: <a href="/samples/text.pdf">text.pdf</a>
  (all pages have text) and <a href="/samples/scanned.pdf">scanned.pdf</a>
  (one page is an image only).
</p>
<form method="post" action="/pdf" enctype="multipart/form-data">
  <label for="pdffile">PDF file</label>
  <input type="file" id="pdffile" name="pdffile" accept=".pdf">
  <label for="term">Search term</label>
  <input type="text" id="term" name="term" maxlength="{max_term_len}" placeholder="e.g. needle">
  <button type="submit">Search PDF</button>
</form>

{results_section}

<script>
function fillExample() {{
  var selfHost = {self_host_js};
  var exampleUrl;
  if (selfHost) {{
    exampleUrl = 'https://' + selfHost + '/any-page';
  }} else {{
    var host = window.location.host;
    exampleUrl = 'http://' + host + '/always-200/example';
  }}
  document.getElementById('urls').value =
    exampleUrl + '\\nhttps://github.com/\\nhttps://github.com/zz-this-page-does-not-exist-3state';
}}
</script>
</body>
</html>
"""

_RESULTS_TEMPLATE = """\
<hr>
<h2>Results</h2>
<p class="exit-code">Exit code: {exit_code}</p>
<p class="{verdict_class}">{verdict_word}</p>
<pre>{report_text}</pre>
"""


def _verdict_class(verdict_word: str) -> str:
    w = verdict_word.upper()
    if w == "OK":
        return "verdict-ok"
    if w == "PROBLEM":
        return "verdict-prob"
    return "verdict-cnv"


def _render_page(
    results_html: str = "",
    prefill_urls: str = "",
) -> bytes:
    first_self_host = _first_self_host()
    # Produce a JS string literal: "\"hostname\"" or "null".
    if first_self_host:
        # Escape any characters that could break a JS string literal.
        escaped = first_self_host.replace("\\", "\\\\").replace('"', '\\"')
        self_host_js = f'"{escaped}"'
    else:
        self_host_js = "null"
    body = _PAGE_TEMPLATE.format(
        github_url=GITHUB_URL,
        max_links=MAX_LINKS,
        max_url_len=MAX_URL_LEN,
        max_term_len=MAX_TERM_LEN,
        prefill_urls=html.escape(prefill_urls),
        results_section=results_html,
        self_host_js=self_host_js,
    )
    return body.encode("utf-8")


def _render_results(report_text: str, exit_code_val: int, verdict: str) -> str:
    return _RESULTS_TEMPLATE.format(
        exit_code=exit_code_val,
        verdict_class=_verdict_class(verdict),
        verdict_word=html.escape(verdict),
        report_text=html.escape(report_text),
    )


def _error_page(message: str) -> bytes:
    err_html = (
        f'<hr><p class="error-msg"><strong>Error:</strong> {html.escape(message)}</p>'
    )
    return _render_page(results_html=err_html)


# ------------------------------------------------------------------
# IP helpers (D7, D13)
# ------------------------------------------------------------------

def _load_trusted_proxies() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Parse DEMO_TRUSTED_PROXIES into a list of networks.

    The env var is a comma-separated list of IPs or CIDR ranges.
    Default: 127.0.0.1 (loopback only).
    """
    raw = os.environ.get("DEMO_TRUSTED_PROXIES", "127.0.0.1")
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry:
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            pass  # ignore malformed entries
    return networks


def _is_trusted_proxy(peer_ip: str) -> bool:
    """Return True if *peer_ip* is in the trusted proxy list."""
    try:
        addr = ipaddress.ip_address(peer_ip)
    except ValueError:
        return False
    for net in _TRUSTED_PROXY_NETWORKS:
        if addr in net:
            return True
    return False


# Loaded once at import time; tests may patch _TRUSTED_PROXY_NETWORKS directly.
_TRUSTED_PROXY_NETWORKS = _load_trusted_proxies()


def _client_ip(handler: "DemoHandler") -> str:
    """Return the client IP, honouring X-Forwarded-For from trusted proxies (D13).

    When the direct peer is a trusted proxy and X-Forwarded-For is present,
    the client IP is the LAST entry in the header (the one the trusted proxy
    appended, which is the address it received the request from).

    When the direct peer is not trusted, its address is used as-is and
    X-Forwarded-For is ignored.
    """
    peer_ip = handler.client_address[0]
    if _is_trusted_proxy(peer_ip):
        xff = handler.headers.get("X-Forwarded-For", "")
        if xff:
            entries = [e.strip() for e in xff.split(",")]
            last = entries[-1]
            if last:
                return last
    return peer_ip


# ------------------------------------------------------------------
# Link-run helper
# ------------------------------------------------------------------

def _run_linkcheck(urls: list[str], own_port: int | None = None) -> tuple[str, int]:
    """Run linkcheck on *urls* and return (report_text, exit_code).

    Uses the SSRF guard. Total run limited to LINK_RUN_TIMEOUT seconds.
    When *own_port* is provided, self-host URLs bypass the guard and
    connect to 127.0.0.1:*own_port* over plain HTTP (D14).
    """
    from apps.linkcheck.linkcheck import make_check_fn, _HostState
    from threestate.report import exit_code as report_exit_code, format_text
    from threestate.runner import run

    self_hosts = _load_self_hosts()
    host_states: dict[str, _HostState] = {}
    check_fn = make_check_fn(
        host_states,
        url_guard=check_url_allowed,
        self_hosts=self_hosts if self_hosts else None,
        own_port=own_port,
    )

    per_item_timeout = max(1.0, LINK_RUN_TIMEOUT / len(urls))
    result = run(urls, check_fn, timeout=per_item_timeout)
    return format_text(result), report_exit_code(result)


# ------------------------------------------------------------------
# Request handler
# ------------------------------------------------------------------

class DemoHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the demo server."""

    def log_message(self, fmt: str, *args: object) -> None:  # noqa: D102
        pass  # suppress access logs (no PII in logs)

    # ------------------------------------------------------------------
    # Routing
    # ------------------------------------------------------------------

    def do_GET(self) -> None:
        # D14: if the Host header matches a self-host, serve 200 for every path.
        host_header = self.headers.get("Host", "").split(":")[0].lower()
        if host_header and host_header in _load_self_hosts():
            self._serve_always_200()
            return

        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            self._serve_index()
        elif path == "/healthz":
            self._serve_healthz()
        elif path.startswith("/always-200/"):
            self._serve_always_200()
        elif path == "/samples/text.pdf":
            self._serve_sample_pdf(_get_sample_text_pdf)
        elif path == "/samples/scanned.pdf":
            self._serve_sample_pdf(_get_sample_scanned_pdf)
        else:
            self._send_404()

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path == "/links":
            self._handle_links()
        elif path == "/pdf":
            self._handle_pdf()
        else:
            self._send_404()

    # ------------------------------------------------------------------
    # GET handlers
    # ------------------------------------------------------------------

    def _serve_index(self) -> None:
        body = _render_page()
        self._send_html(200, body)

    def _serve_healthz(self) -> None:
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_always_200(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(ALWAYS_200_BODY)))
        self.end_headers()
        self.wfile.write(ALWAYS_200_BODY)

    def _serve_sample_pdf(self, pdf_factory) -> None:
        try:
            data = pdf_factory()
        except Exception:
            self._send_500()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition", "inline")
        self.end_headers()
        self.wfile.write(data)

    def _send_404(self) -> None:
        body = b"Not found."
        self.send_response(404)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_500(self) -> None:
        body = b"Internal server error."
        self.send_response(500)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_429(self) -> None:
        body = (
            b"Rate limit exceeded. You may run at most 20 checks per hour. "
            b"Please try again later."
        )
        self.send_response(429)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ------------------------------------------------------------------
    # POST handlers
    # ------------------------------------------------------------------

    def _handle_links(self) -> None:
        # Rate limit check (D7).
        ip = _client_ip(self)
        if not _RATE_LIMITER.is_allowed(ip):
            self._send_429()
            return

        content_length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(content_length)
        params = urllib.parse.parse_qs(raw.decode("utf-8", errors="replace"))
        raw_text = params.get("urls", [""])[0]

        # Validate input (D3).
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]

        if not lines:
            body = _error_page("No URLs submitted.")
            self._send_html(400, body)
            return

        if len(lines) > MAX_LINKS:
            body = _error_page(
                f"Too many URLs: {len(lines)} submitted, max {MAX_LINKS}."
            )
            self._send_html(400, body)
            return

        errors: list[str] = []
        for ln in lines:
            if len(ln) > MAX_URL_LEN:
                errors.append(f"URL too long (>{MAX_URL_LEN} chars): {ln[:60]}...")
            elif not (ln.startswith("http://") or ln.startswith("https://")):
                errors.append(f"Not an http/https URL: {ln[:80]}")

        if errors:
            msg = "Invalid input: " + "; ".join(errors[:3])
            body = _error_page(msg)
            self._send_html(400, body)
            return

        # Run the check (D5).
        try:
            own_port = self.server.server_address[1]
            report_text, code = _run_linkcheck(lines, own_port=own_port)
        except Exception:
            body = _error_page("Unexpected error running linkcheck.")
            self._send_html(500, body)
            return

        verdict = _extract_verdict(report_text)
        results_html = _render_results(report_text, code, verdict)
        body = _render_page(
            results_html=results_html,
            prefill_urls=raw_text,
        )
        self._send_html(200, body)

    def _handle_pdf(self) -> None:
        # Rate limit check (D7).
        ip = _client_ip(self)
        if not _RATE_LIMITER.is_allowed(ip):
            self._send_429()
            return

        content_type = self.headers.get("Content-Type", "")
        content_length = int(self.headers.get("Content-Length", 0))

        # Read the body into memory (bounded by MAX_PDF_BYTES + overhead).
        # Reject clearly oversized requests early.
        if content_length > MAX_PDF_BYTES + 8192:
            body = _error_page(
                f"Upload too large. Maximum size is {MAX_PDF_BYTES // 1024 // 1024} MB."
            )
            self._send_html(413, body)
            return

        raw_body = self.rfile.read(content_length)

        # Parse multipart form.
        # Reconstruct a fake HTTP message so email can parse the multipart body.
        fake_msg_bytes = (
            f"Content-Type: {content_type}\r\n\r\n".encode()
            + raw_body
        )
        try:
            msg = message_from_bytes(fake_msg_bytes)
        except Exception:
            body = _error_page("Could not parse form data.")
            self._send_html(400, body)
            return

        # Walk parts to extract term and PDF file.
        term: str = ""
        pdf_bytes: bytes | None = None

        for part in msg.walk():
            disposition = part.get("Content-Disposition", "")
            if not disposition:
                continue
            # Parse the Content-Disposition header to get the name.
            disp_msg = message_from_bytes(
                f"Content-Disposition: {disposition}\r\n\r\n".encode()
            )
            name = disp_msg.get_param("name", header="content-disposition")
            filename = disp_msg.get_param("filename", header="content-disposition")
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            if name == "term":
                term = payload.decode("utf-8", errors="replace").strip()
            elif name == "pdffile":
                pdf_bytes = payload

        if not (MIN_TERM_LEN <= len(term) <= MAX_TERM_LEN):
            body = _error_page(
                f"Search term must be {MIN_TERM_LEN}-{MAX_TERM_LEN} characters."
            )
            self._send_html(400, body)
            return

        if pdf_bytes is None:
            body = _error_page("No PDF file uploaded.")
            self._send_html(400, body)
            return

        # Validate size (D6).
        if len(pdf_bytes) > MAX_PDF_BYTES:
            body = _error_page(
                f"PDF too large. Maximum size is {MAX_PDF_BYTES // 1024 // 1024} MB."
            )
            self._send_html(413, body)
            return

        # Validate magic bytes (D6).
        if not pdf_bytes[:5] == PDF_MAGIC:
            body = _error_page(
                "File does not look like a PDF (must start with %PDF-)."
            )
            self._send_html(400, body)
            return

        # Write to temp file, run check, always delete (D6).
        tmp_path: str | None = None
        try:
            fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
            with os.fdopen(fd, "wb") as fh:
                fh.write(pdf_bytes)

            from apps.pdfcheck.pdfcheck import check_pdf
            from threestate.report import exit_code as report_exit_code, format_text

            result = check_pdf(tmp_path, term)
            report_text = format_text(result)
            code = report_exit_code(result)
        except Exception:
            body = _error_page("Unexpected error running pdfcheck.")
            self._send_html(500, body)
            return
        finally:
            if tmp_path is not None and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        verdict = _extract_verdict(report_text)
        results_html = _render_results(report_text, code, verdict)
        body = _render_page(results_html=results_html)
        self._send_html(200, body)

    # ------------------------------------------------------------------
    # Response helper
    # ------------------------------------------------------------------

    def _send_html(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


# ------------------------------------------------------------------
# Utilities
# ------------------------------------------------------------------

def _extract_verdict(report_text: str) -> str:
    """Extract the verdict word from a report string."""
    for line in report_text.splitlines():
        if line.startswith("VERDICT:"):
            after = line[len("VERDICT:"):].strip()
            # 'after' may be 'OK', 'PROBLEM - reason', or 'COULD NOT VERIFY - reason'
            # Return just the state word(s).
            if after.startswith("COULD NOT VERIFY"):
                return "COULD NOT VERIFY"
            if after.startswith("PROBLEM"):
                return "PROBLEM"
            if after.startswith("OK"):
                return "OK"
            return after
    return "COULD NOT VERIFY"


# ------------------------------------------------------------------
# Entry point
# ------------------------------------------------------------------

def make_server(host: str = "0.0.0.0", port: int = 8080) -> ThreadingHTTPServer:
    """Create and return the demo server (does not start it)."""
    server = ThreadingHTTPServer((host, port), DemoHandler)
    return server


def main() -> None:  # pragma: no cover
    server = make_server()
    print(f"Demo server running on http://0.0.0.0:8080")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
