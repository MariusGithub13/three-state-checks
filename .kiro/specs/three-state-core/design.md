# Design

- `threestate/result.py`: `State` enum, `Item` (id, state, detail), `Result` (state, examined, total, findings, unverified, reason). `Result.__post_init__` enforces R2.
- `threestate/runner.py`: `run(items, check_fn, timeout)` calls `check_fn` per item, catches every exception and timeout as unverified (R3), counts, and combines with the precedence of R4.
- `threestate/report.py`: text and JSON output, the `examined N of M` line and the verdict line (R5); `exit_code(result)`.
- `threestate/control.py`: helper for "nonsense control" checks: given a real probe and a control probe, decide whether the real answer means anything.
- `apps/linkcheck/`: CLI `linkcheck URLS.txt`; per host one nonsense-path control (cached); 404/410 on the control makes the host trustworthy.
- `apps/pdfcheck/`: CLI `pdfcheck FILE.pdf TERM`; per page text extraction; pages with no text are unverified; a match is a finding (reported as OK-with-match, the term was found); no match with all pages read = OK "not present"; no match with unread pages = COULD_NOT_VERIFY.
