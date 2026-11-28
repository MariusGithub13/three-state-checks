# Tasks: apps/linkcheck

- [x] 1. Folder, CLI skeleton reading URLS.txt (L1); test that comments and blank lines are skipped and `total` is right.
- [x] 2. Per-host control with cache (L2); test that a host is probed once however many URLs it has.
- [x] 3. Verdict per item from control + answer (L3, L4); tests against `EverythingIs200` (all COULD_NOT_VERIFY) and `Honest` (OK and PROBLEM).
- [x] 4. Read failures (L5) and redirects (L6); tests with a closed port and a 3-hop redirect.
- [x] 5. Property-based test: for any mix of hosts and answers, a 200 from a host whose control was 200 is never OK.
- [x] 6. App README with one example run per verdict (copy real output).
