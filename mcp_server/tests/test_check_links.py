"""check_links through MCP. No real network or DNS: only IP literals that
the guard refuses, and input validation."""

from __future__ import annotations

import pytest

from mcp_server.tests.helpers import ServerProcess


@pytest.fixture(scope="module")
def server():
    s = ServerProcess()
    yield s
    s.close()


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://10.0.0.1/page",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://[fe80::1]/",
    ],
)
def test_guarded_address_is_could_not_verify(server, url):
    result = server.call("check_links", {"urls": [url]})["result"]
    assert result["isError"] is True
    data = result["structuredContent"]
    assert data["state"] == "COULD_NOT_VERIFY"
    assert data["examined"] == 0 and data["total"] == 1
    assert data["unverified"][0]["id"] == url
    assert "not allowed" in data["unverified"][0]["detail"]
    text = result["content"][0]["text"]
    assert "examined 0 of 1" in text
    assert text.splitlines()[-1].startswith("VERDICT: COULD NOT VERIFY")


def test_several_guarded_addresses(server):
    urls = ["http://127.0.0.1/a", "http://10.1.2.3/b"]
    result = server.call("check_links", {"urls": urls})["result"]
    assert result["isError"] is True
    assert result["structuredContent"]["total"] == 2


def test_more_than_50_urls(server):
    urls = [f"http://127.0.0.1/{i}" for i in range(51)]
    reply = server.call("check_links", {"urls": urls})
    assert reply["error"]["code"] == -32602
    assert "50" in reply["error"]["message"]


@pytest.mark.parametrize(
    "arguments, fragment",
    [
        ({"urls": "http://127.0.0.1/"}, "urls"),
        ({"urls": [1]}, "urls[0]"),
        ({"urls": ["http://127.0.0.1/", None]}, "urls[1]"),
        ({"urls": []}, "empty"),
        ({}, "urls"),
        ({"urls": ["file:///etc/passwd"]}, "http"),
        ({"urls": ["not a url"]}, "http"),
        ({"urls": ["http://127.0.0.1/"], "extra": True}, "extra"),
    ],
)
def test_invalid_arguments(server, arguments, fragment):
    reply = server.call("check_links", arguments)
    assert reply["error"]["code"] == -32602
    assert fragment in reply["error"]["message"]
    assert server.request("tools/list")["result"]["tools"]
