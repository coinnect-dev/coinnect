"""The hosted /mcp endpoint (streamable HTTP, stateless)."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from coinnect import mcp_server
from coinnect.main import app

client = TestClient(app)
H = {"Accept": "application/json, text/event-stream"}


def rpc(method, params=None, id=1, **kw):
    msg = {"jsonrpc": "2.0", "method": method, "id": id}
    if params is not None:
        msg["params"] = params
    return client.post("/mcp", json=msg, headers=H, **kw)


def test_initialize_negotiates_version():
    r = rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
    assert r.status_code == 200
    res = r.json()["result"]
    assert res["protocolVersion"] == "2025-03-26"
    assert res["serverInfo"]["name"] == "coinnect"
    assert "tools" in res["capabilities"]


def test_tools_list_has_quote():
    names = {t["name"] for t in rpc("tools/list").json()["result"]["tools"]}
    assert {"coinnect_quote", "coinnect_corridors", "coinnect_payment_route"} <= names
    tool = next(t for t in rpc("tools/list").json()["result"]["tools"] if t["name"] == "coinnect_quote")
    assert "inputSchema" in tool


def test_notification_gets_202():
    r = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=H)
    assert r.status_code == 202 and r.content == b""


def test_payment_route_tool_local():
    r = rpc("tools/call", {"name": "coinnect_payment_route", "arguments": {"amount_usd": 0.0001, "frequency": "one-off"}})
    res = r.json()["result"]
    assert res["isError"] is False
    assert "recommended" in res["content"][0]["text"]


def test_unknown_tool_and_method():
    assert rpc("tools/call", {"name": "nope", "arguments": {}}).json()["error"]["code"] == -32602
    assert rpc("nope").json()["error"]["code"] == -32601


def test_bad_json_and_get():
    assert client.post("/mcp", content=b"{", headers=H).status_code == 400
    assert client.get("/mcp").status_code == 405


def test_quote_forwards_caller_ip_and_key(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, *a, headers=None, **k):
            seen["headers"] = dict(headers or {})

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None):
            seen["url"] = url
            return httpx.Response(429, text="slow down", request=httpx.Request("GET", url))

    monkeypatch.setattr(mcp_server.httpx, "AsyncClient", FakeClient)
    r = rpc(
        "tools/call",
        {"name": "coinnect_quote", "arguments": {"from_currency": "USD", "to_currency": "MXN", "amount": 100}},
        )
    # no forwarded header from the test client: caller ip is the TCP peer
    assert seen["url"].endswith("/v1/quote")
    assert seen["headers"]["X-Forwarded-For"]
    assert "API error 429" in r.json()["result"]["content"][0]["text"]

    # X-Forwarded-For is only believed from a proxy on a non-public address (net.client_ip)
    TestClient(app, client=("127.0.0.1", 50000)).post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "coinnect_quote", "arguments": {"from_currency": "USD", "to_currency": "MXN", "amount": 1}}},
        headers={**H, "x-api-key": "k123", "x-forwarded-for": "203.0.113.9"},
    )
    assert seen["headers"]["X-Forwarded-For"] == "203.0.113.9"
    assert seen["headers"]["x-api-key"] == "k123"
    assert mcp_server.CALLER_HEADERS.get() == {}


def test_tools_reach_v1_in_process(monkeypatch):
    """The tool call must not need a listening socket: it goes through the app itself."""
    from coinnect.api import routes

    async def fake_quote_handler(*a, **k):  # pragma: no cover - only to prove routing
        raise AssertionError("not used")

    r = rpc("tools/call", {"name": "coinnect_corridors", "arguments": {}})
    text = r.json()["result"]["content"][0]["text"]
    assert "Could not connect" not in text


def test_server_card_lists_the_same_tools_as_tools_list():
    r = client.get("/.well-known/mcp/server-card.json")
    assert r.status_code == 200
    card = r.json()
    assert card["endpoint"] == "https://coinnect.bot/mcp" and card["transport"] == "streamable-http"
    listed = {t["name"] for t in rpc("tools/list").json()["result"]["tools"]}
    assert {t["name"] for t in card["tools"]} == listed


def test_v1_openapi_json_is_the_openapi_schema():
    r = client.get("/v1/openapi.json")
    assert r.status_code == 200 and r.json()["info"]["title"] == "Coinnect API"
    assert r.json()["paths"] == client.get("/openapi.json").json()["paths"]
