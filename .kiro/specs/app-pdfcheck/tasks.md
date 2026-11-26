# Tasks: apps/pdfcheck

- [ ] 1. Folder, CLI skeleton, page count as total (P1, P6); test on a broken file.
- [ ] 2. Per-page extraction and the scan rule (P2); test fixture with an image-only page.
- [ ] 3. Verdict rules P3 to P5; tests: term found on page 3 of the partial PDF (FOUND), term absent from the full PDF (OK not present), term absent from the partial PDF (COULD_NOT_VERIFY naming page 2).
- [ ] 4. Property-based test: for any set of pages with or without text, "not present" is returned only when every page has text.
- [ ] 5. App README with one example run per verdict (copy real output).
