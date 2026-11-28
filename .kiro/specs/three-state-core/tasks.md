# Tasks

- [x] 1. Core types in `threestate/result.py` with the R2 guard; unit tests.
- [x] 2. Property-based tests (hypothesis): for any list of item outcomes, the combined state follows R4 and a partial run is never OK.
- [x] 3. Runner with per-item timeout and exception capture (R3); tests with a fake check that raises and one that hangs.
- [x] 4. Report module and exit codes (R5); snapshot tests of the text output.
- [x] 5. Control helper (`control.py`); tests.
- [ ] 6. `apps/linkcheck` CLI with the per-host nonsense control; tests against a local test server that answers 200 to everything and one that answers 404 to nonsense.
- [ ] 7. `apps/pdfcheck` CLI; tests with a PDF that has a text page and a scanned (image-only) page.
- [ ] 8. README with a 30-second example of each verdict, and LICENSE (MIT).
