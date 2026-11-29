# three-state-checks

**A check that could not run must never read as a pass.**

Most checks have two answers: pass or fail. Real checks have a third: *I could not look*. A link checker that hits a server answering 200 to every path, a PDF search over pages that are scanned images, a sweep that timed out halfway: all of them usually print "nothing found", and "nothing found" gets read as "there is nothing".

`three-state-checks` is a small Python starter where every check ends in exactly one of three states:

| State | Meaning | Exit code |
|---|---|---|
| OK | Ran over the whole surface, found nothing wrong | 0 |
| PROBLEM | Ran and found something; it says what and where | 1 |
| COULD NOT VERIFY | Did not cover the whole surface; it says which items | 2 |

The core enforces the rule in code, not by convention: a result whose `examined` is lower than `total` cannot be built as OK. The constructor refuses.

## What is in the repository

- **`threestate/`**: the core (Python standard library only). `result.py` holds the three states and the partial-is-never-OK guard, `runner.py` runs each item with a time limit and turns crashes and hangs into COULD NOT VERIFY, `report.py` prints the verdict and sets the exit code, `control.py` compares a real probe with a deliberate nonsense probe.
- **`apps/linkcheck/`**: checks a list of URLs. Before trusting a host, it asks for a nonsense path on that host. A host that answers 200 to nonsense proves nothing, so its 200s become COULD NOT VERIFY. See [apps/linkcheck/README.md](apps/linkcheck/README.md) for real runs of every verdict.
- **`apps/pdfcheck/`**: searches a PDF for a term. Pages with no text layer (scans) are counted as unread, so "not found" with unread pages is COULD NOT VERIFY, never OK. Uses `pypdf`. See [apps/pdfcheck/README.md](apps/pdfcheck/README.md) for real runs of every verdict.

- **`mcp_server/`**: both checks as MCP tools (`check_pdf`, `check_links`) for any MCP client, Kiro included (`.kiro/settings/mcp.json`). Standard library only, stdio. An answer that could not be verified comes back with `isError: true`, so an agent cannot read it as a clean "not present". See [mcp_server/README.md](mcp_server/README.md) for a real exchange per verdict.

Each app is one function that yields per-item outcomes. Counting, precedence and the verdict line come from the core.

## Quick start

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m apps.linkcheck URLS.txt
.venv/bin/python -m apps.pdfcheck FILE.pdf "contract value"
.venv/bin/python -m mcp_server   # MCP server on stdio
```

The test suite runs offline: the link checker is tested against local test servers started inside the tests, and the PDF tests generate their own files.

## How it was built

Built with Kiro (CLI) from the specs in `.kiro/specs/` (one for the core, one for each app), the steering files in `.kiro/steering/`, and the hook in `.kiro/hooks/`. Kiro wrote the code and the tests; a human wrote the specs and reviewed each change. The full story, run by run, including what the tests caught and how review findings went back into the specs: [KIRO.md](KIRO.md). Hosted demo: https://threestate.devaland.com

## License

MIT, see [LICENSE](LICENSE).
