---
inclusion: always
---
# Tech rules

- Python 3.12+, standard library only for the core (`threestate/`). The apps may use one small dependency each if there is no standard-library way (pdfcheck may use `pypdf`).
- Every check returns a `Result` with: `state` (OK | PROBLEM | COULD_NOT_VERIFY), `examined` and `total` counts, `findings` (list), `reason` (string, required unless OK).
- A result whose `examined < total` can never be OK. The core enforces this in the constructor, not by convention.
- Exit codes for every CLI: 0 = OK, 1 = PROBLEM, 2 = COULD NOT VERIFY.
- Every run prints `examined N of N` and ends with one verdict line.
- Tests: run with `.venv/bin/python -m pytest` (pytest and hypothesis are installed in .venv), plus property-based tests with `hypothesis` for the core invariants.
- No em dashes in docs or output. Plain English, short sentences.
