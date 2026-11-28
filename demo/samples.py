"""samples.py: generate sample PDFs for the demo (D8).

make_sample_text_pdf()   - 3 pages, all with text (shows OK when term absent,
                            PROBLEM when term present).
make_sample_scanned_pdf() - 2 pages, page 2 is image-only (shows COULD NOT VERIFY
                            when term is absent because one page cannot be read).
"""

from __future__ import annotations

import io


def make_sample_text_pdf() -> bytes:
    """Return bytes of a 3-page all-text PDF.

    Use pypdf to build it in memory. The content is simple ASCII text long
    enough to pass the scan-detection threshold (20 chars).
    """
    from pypdf import PdfWriter
    from apps.pdfcheck.tests.fixtures.make_fixtures import _add_text_page

    w = PdfWriter()
    _add_text_page(w, "Page one: welcome to the three-state checks demo.")
    _add_text_page(w, "Page two: search for the word needle to trigger PROBLEM.")
    _add_text_page(w, "Page three: all pages have a text layer.")
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def make_sample_scanned_pdf() -> bytes:
    """Return bytes of a 2-page PDF where page 2 has no text layer.

    Searching for a term that does not appear on page 1 will give
    COULD NOT VERIFY because page 2 cannot be read.
    """
    from pypdf import PdfWriter
    from apps.pdfcheck.tests.fixtures.make_fixtures import _add_blank_page, _add_text_page

    w = PdfWriter()
    _add_text_page(w, "Page one has a text layer and can be searched.")
    _add_blank_page(w)  # page 2: image-only, no text
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()
