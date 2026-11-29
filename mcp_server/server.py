"""Stdio MCP server for three-state-checks.

Newline-delimited JSON-RPC 2.0 on stdin and stdout. Logs go to stderr only.
Standard library only.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable, TextIO

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "three-state-checks"
SERVER_VERSION = "0.1.0"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class RpcError(Exception):
    """An error that becomes a JSON-RPC error reply."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def log(message: str) -> None:
    print(f"mcp_server: {message}", file=sys.stderr, flush=True)


# ------------------------------------------------------------------
# Tools
# ------------------------------------------------------------------

# name -> (description, input schema, handler(arguments) -> tool result dict)
TOOLS: dict[str, tuple[str, dict[str, Any], Callable[[dict[str, Any]], dict[str, Any]]]] = {}


def tool_list() -> list[dict[str, Any]]:
    return [
        {"name": name, "description": desc, "inputSchema": schema}
        for name, (desc, schema, _handler) in TOOLS.items()
    ]


# ------------------------------------------------------------------
# Methods
# ------------------------------------------------------------------


def _initialize(params: dict[str, Any]) -> dict[str, Any]:
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {"tools": {}},
        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
    }


def _tools_list(params: dict[str, Any]) -> dict[str, Any]:
    return {"tools": tool_list()}


def _tools_call(params: dict[str, Any]) -> dict[str, Any]:
    name = params.get("name")
    if not isinstance(name, str):
        raise RpcError(INVALID_PARAMS, "params.name must be a string")
    if name not in TOOLS:
        raise RpcError(INVALID_PARAMS, f"unknown tool: {name}")
    arguments = params.get("arguments", {})
    if not isinstance(arguments, dict):
        raise RpcError(INVALID_PARAMS, "params.arguments must be an object")
    return TOOLS[name][2](arguments)


METHODS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "initialize": _initialize,
    "tools/list": _tools_list,
    "tools/call": _tools_call,
}

# Notifications are accepted and never answered.
NOTIFICATIONS = {"notifications/initialized"}


def _error_reply(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_line(line: str) -> dict[str, Any] | None:
    """Handle one input line. Return the reply object, or None for no reply."""
    try:
        message = json.loads(line)
    except (ValueError, RecursionError):
        return _error_reply(None, PARSE_ERROR, "parse error: not valid JSON")

    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        return _error_reply(None, INVALID_REQUEST, "invalid request: need a JSON object with a method")

    method = message["method"]
    is_notification = "id" not in message
    req_id = message.get("id")
    if not is_notification and (isinstance(req_id, bool) or not isinstance(req_id, (str, int, float, type(None)))):
        return _error_reply(None, INVALID_REQUEST, "invalid request: bad id")

    if is_notification:
        if method not in NOTIFICATIONS:
            log(f"ignoring unknown notification {method!r}")
        return None

    params = message.get("params", {})
    if not isinstance(params, dict):
        return _error_reply(req_id, INVALID_PARAMS, "params must be an object")

    handler = METHODS.get(method)
    if handler is None:
        return _error_reply(req_id, METHOD_NOT_FOUND, f"method not found: {method}")

    try:
        result = handler(params)
    except RpcError as exc:
        return _error_reply(req_id, exc.code, exc.message)
    except Exception as exc:  # noqa: BLE001 - the server must keep running
        log(f"internal error in {method}: {exc!r}")
        return _error_reply(req_id, INTERNAL_ERROR, f"internal error: {type(exc).__name__}")
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def serve(stdin: TextIO, stdout: TextIO) -> None:
    for line in stdin:
        if not line.strip():
            continue
        reply = handle_line(line)
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()


def main() -> int:
    import mcp_server.tools  # noqa: F401  registers the tools

    log("started")
    try:
        serve(sys.stdin, sys.stdout)
    except KeyboardInterrupt:
        pass
    return 0
