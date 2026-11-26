# Requirements: apps/pdfcheck

Built on the three-state core. Answers "is TERM in this PDF?" and refuses to say "no" when it could not read every page.

## P1. Input
WHEN given a PDF path and a search term THE SYSTEM SHALL treat every page as one item, so `total` = page count.

## P2. A page with no text is a scan, not an empty page
IF a page yields fewer than 20 extractable characters THEN THE SYSTEM SHALL record that page as unverified with the reason "no text layer (scanned page?)".

## P3. Found
IF the term appears on any page THEN THE SYSTEM SHALL list every page number where it appears, with 60 characters of context, and the verdict SHALL say FOUND (state OK, finding = match). A found term needs no full read.

## P4. Not found, and the read was complete
IF the term appears nowhere AND every page yielded text THEN THE SYSTEM SHALL return OK with the reason "not present, all N of N pages read".

## P5. Not found, and the read was partial
IF the term appears nowhere AND at least one page is unverified THEN THE SYSTEM SHALL return COULD_NOT_VERIFY naming the unread pages. It SHALL NOT say "not present".

## P6. Broken file
IF the file cannot be opened or parsed THEN THE SYSTEM SHALL return COULD_NOT_VERIFY with total 0 and the error, exit 2.

## P7. Output and exit
Core report: `examined N of M`, the unread pages, one verdict line, exit 0, 1 or 2. Case-insensitive search by default, `--case` for exact.
