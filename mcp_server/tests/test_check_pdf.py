"""check_pdf through MCP, with generated PDFs."""

from __future__ import annotations

import pytest

from apps.pdfcheck.tests.fixtures.make_fixtures import (
    make_broken_pdf,
    make_partial_pdf,
    make_text_pdf,
)
from mcp_server.tests.helpers import ServerProcess


@pytest.fixture(scope="module")
def server():
    s = ServerProcess()
    yield s
    s.close()


def _pdf(tmp_path, data: bytes) -> str:
    p = tmp_path / "x.pdf"
    p.write_bytes(data)
    return str(p)


def test_found(server, tmp_path):
    result = server.call("check_pdf", {"path": _pdf(tmp_path, make_text_pdf()), "term": "needle"})["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["state"] == "PROBLEM"
    assert result["structuredContent"]["findings"][0]["id"] == "page 2"
    text = result["content"][0]["text"]
    assert result["content"][0]["type"] == "text" and len(result["content"]) == 1
    assert "examined 3 of 3" in text
    assert "VERDICT: PROBLEM" in text


def test_not_present_after_full_read(server, tmp_path):
    result = server.call("check_pdf", {"path": _pdf(tmp_path, make_text_pdf()), "term": "zebra"})["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["state"] == "OK"
    assert "not present" in result["content"][0]["text"]
    assert "examined 3 of 3" in result["content"][0]["text"]


def test_scanned_page_is_could_not_verify(server, tmp_path):
    result = server.call("check_pdf", {"path": _pdf(tmp_path, make_partial_pdf()), "term": "zebra"})["result"]
    assert result["isError"] is True
    assert result["structuredContent"]["state"] == "COULD_NOT_VERIFY"
    assert "not present" not in result["content"][0]["text"]
    assert "VERDICT: COULD NOT VERIFY" in result["content"][0]["text"]


def test_found_on_partial_pdf_is_not_an_error(server, tmp_path):
    result = server.call("check_pdf", {"path": _pdf(tmp_path, make_partial_pdf()), "term": "First page"})["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["state"] == "PROBLEM"


def test_case_sensitive(server, tmp_path):
    path = _pdf(tmp_path, make_text_pdf())
    insensitive = server.call("check_pdf", {"path": path, "term": "NEEDLE"})["result"]
    sensitive = server.call("check_pdf", {"path": path, "term": "NEEDLE", "case_sensitive": True})["result"]
    assert insensitive["structuredContent"]["state"] == "PROBLEM"
    assert sensitive["structuredContent"]["state"] == "OK"


def test_broken_pdf_is_could_not_verify(server, tmp_path):
    result = server.call("check_pdf", {"path": _pdf(tmp_path, make_broken_pdf()), "term": "x"})["result"]
    assert result["isError"] is True


def test_missing_file_is_could_not_verify(server, tmp_path):
    result = server.call("check_pdf", {"path": str(tmp_path / "none.pdf"), "term": "x"})["result"]
    assert result["isError"] is True


@pytest.mark.parametrize(
    "arguments, fragment",
    [
        ({"term": "x"}, "path"),
        ({"path": "a.pdf"}, "term"),
        ({"path": 3, "term": "x"}, "path"),
        ({"path": "a.pdf", "term": ""}, "term"),
        ({"path": "a.pdf", "term": "x", "case_sensitive": "yes"}, "case_sensitive"),
        ({"path": "a.pdf", "term": "x", "extra": 1}, "extra"),
    ],
)
def test_invalid_arguments(server, arguments, fragment):
    reply = server.call("check_pdf", arguments)
    assert reply["error"]["code"] == -32602
    assert fragment in reply["error"]["message"]
    assert server.request("tools/list")["result"]["tools"]
