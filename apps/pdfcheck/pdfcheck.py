"""pdfcheck: search a PDF for a term using the three-state core.

Usage:
    python -m apps.pdfcheck FILE.pdf TERM [--case]

Each page is one item. A page that yields fewer than 20 extractable
characters is treated as unverified (scanned page). A found term returns
OK; a full read with no match returns OK; a partial read with no match
returns COULD_NOT_VERIFY.

Exit codes: 0 = OK, 1 = PROBLEM, 2 = COULD NOT VERIFY.
"""

from __future__ import annotations

import sys
from typing import NamedTuple

from threestate.report import exit_code, print_report
from threestate.result import Item, Result, State

try:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
except ImportError as _exc:
    raise ImportError("pypdf is required: pip install pypdf") from _exc

# ------------------------------------------------------------------
# Constants
# ------------------------------------------------------------------

MIN_TEXT_CHARS = 20  # fewer than this -> treat as scan


# ------------------------------------------------------------------
# Per-page data
# ------------------------------------------------------------------


class _PageInfo(NamedTuple):
    number: int       # 1-based page number
    text: str         # extracted text (may be empty)


# ------------------------------------------------------------------
# Core logic
# ------------------------------------------------------------------


def _extract_pages(pdf_path: str) -> list[_PageInfo]:
    """Open *pdf_path* and return one _PageInfo per page.

    Raises PdfReadError or OSError on failure.
    """
    reader = PdfReader(pdf_path)
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        pages.append(_PageInfo(number=i, text=text))
    return pages


def _context(text: str, term: str, case_sensitive: bool, window: int = 60) -> str:
    """Return up to *window* characters around the first occurrence of *term*."""
    haystack = text if case_sensitive else text.lower()
    needle = term if case_sensitive else term.lower()
    pos = haystack.find(needle)
    if pos == -1:
        return ""
    start = max(0, pos - window // 2)
    end = min(len(text), pos + len(term) + window // 2)
    snippet = text[start:end].replace("\n", " ")
    return snippet.strip()


def check_pdf(pdf_path: str, term: str, case_sensitive: bool = False) -> Result:
    """Run the PDF term search and return a three-state Result.

    Parameters
    ----------
    pdf_path:
        Path to the PDF file.
    term:
        The search term.
    case_sensitive:
        If True, the search is case-sensitive. Default is False.
    """
    # P6: broken file
    try:
        pages = _extract_pages(pdf_path)
    except Exception as exc:  # noqa: BLE001
        return Result(
            state=State.COULD_NOT_VERIFY,
            examined=0,
            total=0,
            reason=f"could not open PDF: {exc}",
        )

    total = len(pages)
    if total == 0:
        return Result(
            state=State.COULD_NOT_VERIFY,
            examined=0,
            total=0,
            reason="PDF has no pages",
        )

    findings: list[Item] = []
    unverified: list[Item] = []
    examined = 0

    for page in pages:
        # P2: scan detection
        if len(page.text) < MIN_TEXT_CHARS:
            unverified.append(Item(
                id=f"page {page.number}",
                state=State.COULD_NOT_VERIFY,
                detail="no text layer (scanned page?)",
            ))
            continue

        examined += 1

        # P3: term found
        needle = term if case_sensitive else term.lower()
        haystack = page.text if case_sensitive else page.text.lower()
        if needle in haystack:
            ctx = _context(page.text, term, case_sensitive)
            findings.append(Item(
                id=f"page {page.number}",
                state=State.PROBLEM,
                detail=ctx,
            ))

    # P3: found on at least one page
    if findings:
        page_list = ", ".join(item.id for item in findings)
        return Result(
            state=State.PROBLEM,
            examined=examined + len(unverified),
            total=total,
            findings=findings,
            unverified=unverified,
            reason=f"found on {page_list}",
        )

    # P5: not found and at least one page is unverified
    if unverified:
        unread = ", ".join(item.id for item in unverified)
        return Result(
            state=State.COULD_NOT_VERIFY,
            examined=examined,
            total=total,
            unverified=unverified,
            reason=f"could not read {unread}",
        )

    # P4: not found and every page was read
    return Result(
        state=State.OK,
        examined=examined,
        total=total,
        reason=f"not present, all {total} of {total} pages read",
    )


# ------------------------------------------------------------------
# CLI entry point
# ------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """Run pdfcheck and return an exit code."""
    if argv is None:
        argv = sys.argv[1:]

    case_sensitive = False
    args = [a for a in argv if a != "--case"]
    if len(argv) != len(args):
        case_sensitive = True

    if len(args) != 2:
        print(
            "Usage: python -m apps.pdfcheck FILE.pdf TERM [--case]",
            file=sys.stderr,
        )
        return 2

    pdf_path, term = args[0], args[1]
    result = check_pdf(pdf_path, term, case_sensitive=case_sensitive)
    print_report(result)
    return exit_code(result)


if __name__ == "__main__":
    sys.exit(main())
