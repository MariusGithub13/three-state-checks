# How Kiro built three-state-checks

## The division of labour
I wrote the specs and the steering and reviewed every change. Kiro wrote the code and the tests. The commit history shows it: every commit that adds code names the spec tasks Kiro completed ("Kiro, spec tasks 3-5", "Kiro, app spec tasks 1-6", ...).

## Kiro CLI, headless, on a server
Everything was built with the Kiro CLI (`kiro-cli chat --no-interactive --trust-all-tools`) on a Linux server, under a separate unprivileged user, so the agent could only touch the project folder. Each run got one short brief: which spec and which tasks, run the suite until green, tick the tasks, one commit, no push. Ten runs built the whole project: the core (two runs), the link checker, the PDF checker, the hosted web demo, and five follow-up runs that implemented review findings.

## Steering: two short files that decide most answers
- `product.md` says what the project is for in one sentence: a check that could not run must never read as a pass. It defines the three states and the two apps.
- `tech.md` holds the rules Kiro must not break: standard library only in the core, the `examined < total` rule enforced in the constructor, exit codes 0/1/2, `examined N of N` on every run, no em dashes in output.
The strategy that mattered most: putting the one invariant (partial is never OK) in steering as a rule about WHERE it is enforced (the constructor), not only WHAT it is. Kiro wrote the guard into `Result.__post_init__` instead of checking it in callers, and every later spec could rely on it.

## Spec-driven development
Four specs, each with requirements (EARS style), design and tasks:
- `three-state-core` (R1 to R6), `app-linkcheck` (L1 to L8), `app-pdfcheck` (P1 to P7), `demo-web` (D1 to D14).
- Each app requirement points back to the core requirement it relies on, so the apps add only what is specific to links or PDFs.
Compared with vibe coding: the requirements are the test plan. Each task names the requirement and the test that proves it, so "done" is checkable, and a 5-task app was built in about four minutes of agent time.

## What the tests caught, run by run
- Core, run 1: the suite failed because a result with a negative `examined` count was rejected by the partial-is-never-OK guard before the counts were validated, so the error named the wrong problem. Kiro reordered the checks.
- Link checker: the "too many redirects" case failed because the custom redirect handler's error was read as an ordinary HTTP status. Kiro separated the two.
- PDF checker: a Hypothesis property failed on Unicode text outside Latin-1 in generated PDFs. Kiro fixed the generator, not the property.
- Web demo: Python 3.13 removed the `cgi` module, so Kiro wrote the multipart upload parsing with the standard library.

## Property-based testing (Hypothesis)
- Core: for any list of item outcomes, a partial run is never OK, and combined results follow PROBLEM > COULD NOT VERIFY > OK with counts preserved.
- Link checker: a 2xx from a host whose nonsense control also answered 2xx is never OK.
- PDF checker: "not present" is returned only when every page has a text layer.
- Web demo: the server never fails on arbitrary input, and lines that are not http or https URLs are always refused.

## Agent hooks
`.kiro/hooks/tests-on-save.json` runs the full suite whenever a Python file is saved in the IDE. In the headless CLI runs there is no save event, so each brief told Kiro to run the suite itself until green, and it did, every run.

## MCP
The last spec (`.kiro/specs/mcp-server`) asked Kiro to expose both checks as MCP tools, standard library only. Kiro wrote the stdio server, the two tool handlers and 39 tests that drive the server as a subprocess, and added one small public function to the link checker instead of copying its logic. `.kiro/settings/mcp.json` registers the server, so Kiro itself can call `check_pdf` and `check_links` in this workspace. The rule survives the trip: COULD NOT VERIFY is returned with `isError: true`.

## Review findings went back into the spec, not into hand edits
The hosted demo runs on a real server next to other services, so I reviewed it as an attacker would and wrote each finding as a new requirement for Kiro to implement:
- D11: connect only to the address that passed the check, so a DNS answer that changes between check and connect cannot reach an internal address (DNS rebinding).
- D12: also refuse IPv4-mapped IPv6 forms of internal addresses, the shared 100.64.0.0/10 range, and the server's own public addresses.
- D13: trust the reverse proxy's client-address header only from configured proxy addresses, so the rate limit is per visitor.
- D14 and task 10: a separate host that answers 200 to everything, so the demo can show COULD NOT VERIFY on purpose. Testing it live found a bug the mocked tests could not see (the address check ran before the self-host path); Kiro fixed it with a regression test that reproduces the live case.
Kiro's code was kept as written. Outside the code, the review rebuilt the Python environment after a server move (Kiro had patched `sys.path` to reach the old one; the patch was removed) and reset the commit author to the maintainer.

## Numbers
319 tests, all green, in about 14 seconds. Core: standard library only. Apps: `apps/linkcheck`, `apps/pdfcheck` (pypdf), plus `mcp_server/` (MCP tools for both). Hosted demo: https://threestate.devaland.com
