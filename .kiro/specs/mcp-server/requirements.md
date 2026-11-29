# Requirements: MCP server

Exposes the two apps to any MCP client (Kiro included) as tools, so an agent gets the same three-state answer a person gets from the CLI. The rule does not change on the way through: a partial read is never "not present".

## M1. Transport and protocol
THE SYSTEM SHALL be a stdio MCP server in `mcp_server/` (run with `python -m mcp_server`), using only the Python standard library: newline-delimited JSON-RPC 2.0 on stdin/stdout, logs on stderr only. It SHALL answer `initialize` (protocolVersion "2024-11-05", capabilities.tools, serverInfo name "three-state-checks"), accept `notifications/initialized` without replying, and answer `tools/list` and `tools/call`.

## M2. Tools
`tools/list` SHALL return exactly two tools with JSON input schemas:
- `check_pdf` {path: string, term: string, case_sensitive?: boolean} -> calls `apps.pdfcheck.pdfcheck.check_pdf`.
- `check_links` {urls: array of strings, max 50} -> uses the linkcheck app's checking function with the same address guard as the CLI (no private, loopback or link-local targets).

## M3. Result shape
`tools/call` SHALL return `content` with one text block = the core text report (`threestate.report.format_text`) and `structuredContent` = the core JSON report (`format_json`, parsed). It SHALL set `isError` true only when the verdict is COULD_NOT_VERIFY, so a client cannot read an unverified answer as a clean one.

## M4. Errors
An unknown method SHALL get JSON-RPC error -32601; an unknown tool or invalid arguments SHALL get -32602 with a message naming the problem; malformed JSON SHALL get -32700. The server SHALL keep running after any error.

## M5. Kiro can use it
`.kiro/settings/mcp.json` SHALL register the server (command `.venv/bin/python`, args ["-m", "mcp_server"]) so Kiro loads it in this workspace.

## M6. Tests
Tests SHALL start the server as a subprocess and talk to it over stdio. They SHALL make no real network or DNS request (links tool tested on a guarded address and on input validation only). Include one property-based test (Hypothesis): for any generated set of PDF pages with and without text, `check_pdf` through MCP returns `isError` false with "not present" only when every page has text.
