# Design: apps/pdfcheck

- Folder: `apps/pdfcheck/` with its own `README.md`, `pdfcheck.py` (`python -m apps.pdfcheck FILE.pdf TERM`), and `tests/`.
- One dependency: `pypdf` (allowed by the tech steering).
- `check_page(page) -> Item` is the one function passed to the core runner (core R6).
- Test fixtures are generated in the test setup, not committed as binaries: a 3-page PDF where page 2 is an image only (built with pypdf from a blank page plus an image XObject), and a 3-page PDF with text on every page.
- No OCR. The app's job is to say honestly that it could not read a page, not to read it.
