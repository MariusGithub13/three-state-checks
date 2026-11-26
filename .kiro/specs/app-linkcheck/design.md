# Design: apps/linkcheck

- Folder: `apps/linkcheck/` with its own `README.md`, `linkcheck.py` (CLI entry `python -m apps.linkcheck URLS.txt`), and `tests/`.
- Standard library only (`urllib.request`, `http.server` for tests).
- `control_for(host)` uses `threestate.control` and is cached in a dict for the run.
- `check_url(url) -> Item` is the one function passed to `threestate.runner.run` (core R6).
- Tests start two local servers on random ports: `EverythingIs200` (answers 200 with the same body to every path) and `Honest` (200 on known paths, 404 otherwise). Plus a port with nothing listening (L5).
