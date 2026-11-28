"""Generate in-memory test PDF fixtures.

All fixtures are built on the fly in test setup using pypdf.
No binary files are committed to the repository.

Fixtures
--------
make_text_pdf()
    A 3-page PDF where every page has a text layer.
    Page 1: "Hello world, this is page one of the document."
    Page 2: "Page two contains the secret word: needle found here."
    Page 3: "Page three ends the document. Nothing more."

make_partial_pdf()
    A 3-page PDF where page 2 has no text (image-only / blank).
    Page 1: "First page of partial PDF, some words."
    Page 2: (blank - no text layer)
    Page 3: "Third page of partial PDF, some more words."

make_broken_pdf()
    A bytes object that is not a valid PDF (truncated/corrupt).
"""

from __future__ import annotations

import io

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    StreamObject,
)


def _add_text_page(writer: PdfWriter, text: str) -> None:
    """Add a page with a simple text layer to *writer*."""
    # Encode text as a simple PDF content stream with a Helvetica font
    page = writer.add_blank_page(width=612, height=792)

    # Build a minimal content stream
    content = (
        "BT\n"
        "/F1 12 Tf\n"
        "72 720 Td\n"
        f"({text}) Tj\n"
        "ET\n"
    )
    content_bytes = content.encode("latin-1")

    stream = DecodedStreamObject()
    stream.set_data(content_bytes)

    content_ref = writer._add_object(stream)

    # Add the font resource so the page can render (not strictly needed for text extraction)
    font_dict = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    font_ref = writer._add_object(font_dict)

    resources = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): font_ref,
        })
    })

    page[NameObject("/Contents")] = content_ref
    page[NameObject("/Resources")] = resources


def _add_blank_page(writer: PdfWriter) -> None:
    """Add a blank page (no text layer) to *writer*."""
    writer.add_blank_page(width=612, height=792)


def make_text_pdf() -> bytes:
    """Return bytes of a 3-page PDF, all pages with text."""
    w = PdfWriter()
    _add_text_page(w, "Hello world, this is page one of the document.")
    _add_text_page(w, "Page two contains the secret word: needle found here.")
    _add_text_page(w, "Page three ends the document. Nothing more.")
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def make_partial_pdf() -> bytes:
    """Return bytes of a 3-page PDF where page 2 has no text layer."""
    w = PdfWriter()
    _add_text_page(w, "First page of partial PDF, some words.")
    _add_blank_page(w)   # page 2: image-only / no text
    _add_text_page(w, "Third page of partial PDF, some more words.")
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def make_broken_pdf() -> bytes:
    """Return bytes that cannot be parsed as a PDF."""
    return b"%PDF-1.4\ngarbage data that is not a valid PDF\x00\xff"
