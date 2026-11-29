"""Protocol tests: the server runs as a subprocess and talks over stdio."""

from __future__ import annotations

import json

import pytest

from mcp_server.tests.helpers import ServerProcess


@pytest.fixture
def server():
    s = ServerProcess()
    yield s
    s.close()


def test_initialize(server):
    reply = server.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}})
    assert reply["id"] == 1
    result = reply["result"]
    assert result["protocolVersion"] == "2024-11-05"
    assert "tools" in result["capabilities"]
    assert result["serverInfo"]["name"] == "three-state-checks"


def test_initialized_notification_gets_no_reply(server):
    server.send_raw(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
    assert server.expect_silence()
    assert server.request("tools/list")["id"] == 1


def test_tools_list_has_exactly_two_tools(server):
    tools = server.request("tools/list")["result"]["tools"]
    assert sorted(t["name"] for t in tools) == ["check_links", "check_pdf"]
    for tool in tools:
        assert tool["inputSchema"]["type"] == "object"
    by_name = {t["name"]: t for t in tools}
    assert by_name["check_pdf"]["inputSchema"]["required"] == ["path", "term"]
    assert by_name["check_links"]["inputSchema"]["properties"]["urls"]["maxItems"] == 50


def test_unknown_method(server):
    reply = server.request("no/such/method")
    assert reply["error"]["code"] == -32601


def test_unknown_notification_gets_no_reply(server):
    server.send_raw(json.dumps({"jsonrpc": "2.0", "method": "no/such/notification"}))
    assert server.expect_silence()


def test_unknown_tool(server):
    reply = server.call("nope", {})
    assert reply["error"]["code"] == -32602
    assert "nope" in reply["error"]["message"]


def test_malformed_json_then_keeps_running(server):
    server.send_raw("{this is not json")
    reply = server.read()
    assert reply["error"]["code"] == -32700
    assert reply["id"] is None
    assert server.request("tools/list")["result"]["tools"]


def test_non_object_request(server):
    server.send_raw("[1, 2]")
    assert server.read()["error"]["code"] == -32600
    assert server.request("tools/list")["result"]["tools"]


def test_bad_arguments_type(server):
    reply = server.request("tools/call", {"name": "check_pdf", "arguments": [1]})
    assert reply["error"]["code"] == -32602
