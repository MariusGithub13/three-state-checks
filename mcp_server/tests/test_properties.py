"""Property-based test through MCP (M6).

For any set of PDF pages with and without text, check_pdf returns
isError false with "not present" only when every page has text.
"""

from __future__ import annotations

import io
import os
import tempfile

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pypdf import PdfWriter

from apps.pdfcheck.tests.fixtures.make_fixtures import _add_blank_page, _add_text_page
from mcp_server.tests.helpers import ServerProcess

TERM = "needle"
PLAIN = "This page has a readable text layer, page {n}."
WITH_TERM = "This page has a readable text layer and a needle, page {n}."

# Each page: None = no text (scan), False = text without the term, True = text with it.
pages_strategy = st.lists(st.sampled_from([None, False, True]), min_size=1, max_size=6)


def _build_pdf(pages: list[bool | None]) -> bytes:
    writer = PdfWriter()
    for n, page in enumerate(pages, start=1):
        if page is None:
            _add_blank_page(writer)
        else:
            _add_text_page(writer, (WITH_TERM if page else PLAIN).format(n=n))
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.fixture(scope="module")
def server():
    s = ServerProcess()
    yield s
    s.close()


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(pages=pages_strategy)
def test_not_present_only_after_full_read(server, pages):
    fd, path = tempfile.mkstemp(suffix=".pdf")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(_build_pdf(pages))
        result = server.call("check_pdf", {"path": path, "term": TERM})["result"]
    finally:
        os.unlink(path)

    text = result["content"][0]["text"]
    state = result["structuredContent"]["state"]
    every_page_read = None not in pages
    found = True in pages
    says_not_present = (result["isError"] is False) and ("not present" in text)

    # The property from M6.
    assert says_not_present == (every_page_read and not found)
    # isError is set exactly when the verdict is COULD NOT VERIFY.
    assert result["isError"] == (state == "COULD_NOT_VERIFY")
    assert result["isError"] == (not found and not every_page_read)
    assert f"of {len(pages)}" in text.splitlines()[0]
