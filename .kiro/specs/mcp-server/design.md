# Design: MCP server

- `mcp_server/__init__.py`, `mcp_server/__main__.py`, `mcp_server/server.py`: a read-loop over stdin lines, `json.loads`, dispatch table {initialize, notifications/initialized, tools/list, tools/call}, one `json.dumps` line per reply, `flush()` after each.
- Tool handlers are thin: validate arguments, call the existing app function, wrap the `Result` with the core report functions. No logic is duplicated from the apps; if a handler needs something the app does not expose, add a small public function to the app rather than copying code.
- `isError = (result.state is State.COULD_NOT_VERIFY)`.
- `.kiro/settings/mcp.json`: `{"mcpServers": {"three-state-checks": {"command": ".venv/bin/python", "args": ["-m", "mcp_server"]}}}`.
- Tests in `mcp_server/tests/`, a helper that spawns the server, sends lines and reads replies with a timeout.
