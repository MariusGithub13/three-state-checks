# Tasks: MCP server

- [ ] 1. Server skeleton: stdio loop, initialize, notifications/initialized, tools/list, error codes (M1, M2 list part, M4); subprocess tests.
- [ ] 2. `check_pdf` tool (M2, M3); tests with generated PDFs: FOUND, not present (full read), COULD_NOT_VERIFY (scanned page) with isError true.
- [ ] 3. `check_links` tool (M2, M3); tests: guarded address -> unverified, more than 50 urls -> -32602, wrong type -> -32602. No real network.
- [ ] 4. Property-based test through MCP (M6).
- [ ] 5. `.kiro/settings/mcp.json` (M5) and `mcp_server/README.md` with one real example exchange per verdict (copy real output from running the server).
