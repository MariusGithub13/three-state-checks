# pdfcheck

Searches a PDF for a term and reports one of three verdicts: FOUND, NOT PRESENT, or COULD NOT VERIFY.

The key rule: if any page could not be read (scanned image, no text layer), a "not found" result becomes COULD NOT VERIFY. The app refuses to say a term is absent when it could not check every page.

## Usage

```
python -m apps.pdfcheck FILE.pdf TERM [--case]
```

- `FILE.pdf` - path to the PDF to search
- `TERM` - the string to search for
- `--case` - use case-sensitive matching (default is case-insensitive)

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | OK - term not present, all pages read |
| 1 | PROBLEM - term found (with page numbers and context) |
| 2 | COULD NOT VERIFY - file broken, or at least one page had no text layer |

## Three verdicts with real output

### Term not found, all pages read (exit 0)

```
$ python -m apps.pdfcheck document.pdf xyzzy_absent
examined 3 of 3

VERDICT: OK - not present, all 3 of 3 pages read
```

### Term found (exit 1)

```
$ python -m apps.pdfcheck document.pdf needle
examined 3 of 3

problems found:
  - page 2 (two contains the secret word: needle found here.)

VERDICT: PROBLEM - found on page 2
```

### Term not found, but one page had no text layer (exit 2)

```
$ python -m apps.pdfcheck scanned.pdf xyzzy_absent
examined 2 of 3

could not verify:
  - page 2 (no text layer (scanned page?))

VERDICT: COULD NOT VERIFY - could not read page 2
```

### Broken or unreadable file (exit 2)

```
$ python -m apps.pdfcheck corrupt.pdf term
examined 0 of 0

VERDICT: COULD NOT VERIFY - could not open PDF: Stream has ended unexpectedly
```

## How it works

Each page is one item. The app extracts the text layer from each page using `pypdf`. A page that yields fewer than 20 characters is treated as a scanned image with no readable text.

- Term found on any page: PROBLEM (state OK in the core sense means "the check ran and found something"; PROBLEM here means the searched term was located).
- Term not found, every page has text: OK.
- Term not found, at least one page is unreadable: COULD NOT VERIFY. The app never says "not present" when it could not check all pages.

No OCR is performed. If a page is a scanned image, the app reports it cannot verify that page, rather than silently skipping it.

## Running the tests

```
.venv/bin/python -m pytest apps/pdfcheck/tests/ -v
```

Test PDFs are generated in memory during test setup. No binary fixtures are committed to the repository.
