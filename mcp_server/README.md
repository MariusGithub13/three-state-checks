# mcp_server

A stdio MCP server that exposes the two apps as tools. An agent gets the same three-state answer a person gets from the CLI. A partial read is never reported as "not present".

Standard library only. Newline-delimited JSON-RPC 2.0 on stdin and stdout. Logs go to stderr.

## Run

```
.venv/bin/python -m mcp_server
```

Kiro loads it in this workspace through `.kiro/settings/mcp.json`.

## Tools

- `check_pdf` `{path: string, term: string, case_sensitive?: boolean}`. Calls `apps.pdfcheck.pdfcheck.check_pdf`. A relative `path` is resolved from the server's working directory.
- `check_links` `{urls: array of strings, 1 to 50}`. Calls `apps.linkcheck.linkcheck.check_urls` with the address guard from `demo/guard.py`. Private, loopback and link-local targets are refused before any request and come back as COULD NOT VERIFY. The whole call is limited to about 60 seconds. Each URL must be http or https with a host.

## Result shape

Every `tools/call` result has:

- `content`: one text block with the core text report (`threestate.report.format_text`).
- `structuredContent`: the core JSON report (`threestate.report.format_json`, parsed).
- `isError`: true only when the verdict is COULD NOT VERIFY. A client cannot read an unverified answer as a clean one.

## Errors

- `-32700`: the line is not valid JSON.
- `-32600`: the message is not a JSON-RPC request object.
- `-32601`: unknown method.
- `-32602`: unknown tool or invalid arguments. The message names the problem.

The server keeps running after any error. `notifications/initialized` gets no reply.

## Real exchanges

Captured by piping one request per line into `.venv/bin/python -m mcp_server`. `report.pdf` has 3 pages with text, and page 2 contains "needle". `scan.pdf` has 3 pages, and page 2 has no text layer. Both were made with `apps/pdfcheck/tests/fixtures/make_fixtures.py`. Each block shows the request (`>`) and the reply (`<`).

### Handshake

```
> {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"readme","version":"0"}}}
< {"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "three-state-checks", "version": "0.1.0"}}}
> {"jsonrpc":"2.0","method":"notifications/initialized"}
```

The notification gets no reply.

### OK: not present, every page read

```
> {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"check_pdf","arguments":{"path":"report.pdf","term":"zebra"}}}
< {"jsonrpc": "2.0", "id": 3, "result": {"content": [{"type": "text", "text": "examined 3 of 3\n\nVERDICT: OK - not present, all 3 of 3 pages read"}], "structuredContent": {"state": "OK", "examined": 3, "total": 3, "reason": "not present, all 3 of 3 pages read", "findings": [], "unverified": []}, "isError": false}}
```

### PROBLEM: found

```
> {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"check_pdf","arguments":{"path":"report.pdf","term":"needle"}}}
< {"jsonrpc": "2.0", "id": 4, "result": {"content": [{"type": "text", "text": "examined 3 of 3\n\nproblems found:\n  - page 2 (two contains the secret word: needle found here.)\n\nVERDICT: PROBLEM - found on page 2"}], "structuredContent": {"state": "PROBLEM", "examined": 3, "total": 3, "reason": "found on page 2", "findings": [{"id": "page 2", "state": "PROBLEM", "detail": "two contains the secret word: needle found here."}], "unverified": []}, "isError": false}}
```

### COULD NOT VERIFY: a scanned page

```
> {"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"check_pdf","arguments":{"path":"scan.pdf","term":"zebra"}}}
< {"jsonrpc": "2.0", "id": 5, "result": {"content": [{"type": "text", "text": "examined 2 of 3\n\ncould not verify:\n  - page 2 (no text layer (scanned page?))\n\nVERDICT: COULD NOT VERIFY - could not read page 2"}], "structuredContent": {"state": "COULD_NOT_VERIFY", "examined": 2, "total": 3, "reason": "could not read page 2", "findings": [], "unverified": [{"id": "page 2", "state": "COULD_NOT_VERIFY", "detail": "no text layer (scanned page?)"}]}, "isError": true}}
```

### COULD NOT VERIFY: a guarded address

```
> {"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"check_links","arguments":{"urls":["http://127.0.0.1/admin"]}}}
< {"jsonrpc": "2.0", "id": 6, "result": {"content": [{"type": "text", "text": "examined 0 of 1\n\ncould not verify:\n  - http://127.0.0.1/admin (address not allowed in the demo)\n\nVERDICT: COULD NOT VERIFY - address not allowed in the demo"}], "structuredContent": {"state": "COULD_NOT_VERIFY", "examined": 0, "total": 1, "reason": "address not allowed in the demo", "findings": [], "unverified": [{"id": "http://127.0.0.1/admin", "state": "COULD_NOT_VERIFY", "detail": "address not allowed in the demo"}]}, "isError": true}}
```

The reason text comes from `demo/guard.py`, which the server reuses unchanged.

### Errors

```
> {"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"check_links","arguments":{"urls":"http://example.com/"}}}
< {"jsonrpc": "2.0", "id": 7, "error": {"code": -32602, "message": "urls must be an array of strings"}}
> {"jsonrpc":"2.0","id":8,"method":"no/such/method"}
< {"jsonrpc": "2.0", "id": 8, "error": {"code": -32601, "message": "method not found: no/such/method"}}
> {not json
< {"jsonrpc": "2.0", "id": null, "error": {"code": -32700, "message": "parse error: not valid JSON"}}
```

## Tests

```
.venv/bin/python -m pytest -q mcp_server
```

The tests start the server as a subprocess and talk to it over stdio. They make no network or DNS request. The links tool is tested only on IP literals the guard refuses and on input validation.
