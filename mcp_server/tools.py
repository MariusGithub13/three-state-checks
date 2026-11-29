"""Tool definitions: schemas and handlers. Handlers are thin wrappers."""

from __future__ import annotations

import json
import urllib.parse
from typing import Any

from mcp_server.server import INVALID_PARAMS, TOOLS, RpcError
from threestate.report import format_json, format_text
from threestate.result import Result, State

MAX_URLS = 50
LINK_RUN_TIMEOUT = 60.0  # seconds, whole check_links call

CHECK_PDF_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "description": "Path to the PDF file."},
        "term": {"type": "string", "description": "Text to search for."},
        "case_sensitive": {"type": "boolean", "description": "Default false."},
    },
    "required": ["path", "term"],
}

CHECK_LINKS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "urls": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 1,
            "maxItems": MAX_URLS,
            "description": f"URLs to check, at most {MAX_URLS}.",
        },
    },
    "required": ["urls"],
}


def wrap_result(result: Result) -> dict[str, Any]:
    """Wrap a core Result. isError is true only for COULD NOT VERIFY."""
    return {
        "content": [{"type": "text", "text": format_text(result)}],
        "structuredContent": json.loads(format_json(result)),
        "isError": result.state is State.COULD_NOT_VERIFY,
    }


def _reject(message: str) -> RpcError:
    return RpcError(INVALID_PARAMS, message)


def _check_keys(arguments: dict[str, Any], allowed: set[str]) -> None:
    extra = sorted(set(arguments) - allowed)
    if extra:
        raise _reject(f"unknown argument: {', '.join(extra)}")


def handle_check_pdf(arguments: dict[str, Any]) -> dict[str, Any]:
    from apps.pdfcheck.pdfcheck import check_pdf

    _check_keys(arguments, {"path", "term", "case_sensitive"})
    path = arguments.get("path")
    term = arguments.get("term")
    case_sensitive = arguments.get("case_sensitive", False)
    if not isinstance(path, str) or not path:
        raise _reject("path must be a non-empty string")
    if not isinstance(term, str) or not term:
        raise _reject("term must be a non-empty string")
    if not isinstance(case_sensitive, bool):
        raise _reject("case_sensitive must be a boolean")
    return wrap_result(check_pdf(path, term, case_sensitive=case_sensitive))


def handle_check_links(arguments: dict[str, Any]) -> dict[str, Any]:
    from apps.linkcheck.linkcheck import check_urls
    from demo.guard import check_url_allowed

    _check_keys(arguments, {"urls"})
    urls = arguments.get("urls")
    if not isinstance(urls, list):
        raise _reject("urls must be an array of strings")
    if not urls:
        raise _reject("urls must not be empty")
    if len(urls) > MAX_URLS:
        raise _reject(f"urls has {len(urls)} items, the maximum is {MAX_URLS}")
    for index, url in enumerate(urls):
        if not isinstance(url, str):
            raise _reject(f"urls[{index}] must be a string")
        parsed = urllib.parse.urlparse(url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise _reject(f"urls[{index}] must be an http or https URL with a host")
    clean = [url.strip() for url in urls]
    # Same budget as the demo: the whole run stays near LINK_RUN_TIMEOUT.
    item_timeout = max(1.0, LINK_RUN_TIMEOUT / len(clean))
    return wrap_result(check_urls(clean, url_guard=check_url_allowed, item_timeout=item_timeout))


TOOLS["check_pdf"] = (
    "Search a PDF for a term. Returns OK (not present, every page read), "
    "PROBLEM (found, with pages), or COULD NOT VERIFY (a page could not be read; "
    "this is never the same as not present).",
    CHECK_PDF_SCHEMA,
    handle_check_pdf,
)
TOOLS["check_links"] = (
    "Check URLs. Each host gets a nonsense-path control request first. "
    "Private, loopback and link-local addresses are refused and reported as COULD NOT VERIFY.",
    CHECK_LINKS_SCHEMA,
    handle_check_links,
)
