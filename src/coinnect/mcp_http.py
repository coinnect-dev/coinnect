"""Hosted MCP endpoint: streamable HTTP at /mcp (stateless, JSON responses).

Remote MCP clients POST JSON-RPC 2.0 messages here. The tools are the same ones the stdio
server exposes (coinnect.mcp_server); each tool call goes to this API's own /v1 routes with
the remote caller's IP and key forwarded, so /mcp is rate-limited exactly like /v1.

Written against the transport spec directly instead of the SDK's session manager: the SDK's
server API changed shape between mcp 1.x and 2.x, and this endpoint needs no sessions,
no server-initiated messages and no streaming.
"""

import json
import logging

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from coinnect import mcp_server
from coinnect.net import client_ip

logger = logging.getLogger("coinnect.mcp_http")

router = APIRouter()

SUPPORTED_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "coinnect", "version": "0.1.0"}
MAX_BODY = 64 * 1024


def _err(msg_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _ok(msg_id, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _caller_headers(request: Request) -> dict:
    headers = {"X-Forwarded-For": client_ip(request), "User-Agent": request.headers.get("user-agent", "mcp-remote")}
    for name in ("x-api-key", "authorization"):
        if request.headers.get(name):
            headers[name] = request.headers[name]
    return headers


async def _handle(msg: dict, request: Request):
    """One JSON-RPC message → response dict, or None for notifications."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _err(None, -32600, "Invalid Request")
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}
    is_notification = "id" not in msg

    if not isinstance(method, str):
        # A response or garbage from the client; nothing to answer.
        return None if is_notification or "result" in msg or "error" in msg else _err(msg_id, -32600, "Invalid Request")
    if is_notification:
        return None

    if method == "initialize":
        wanted = params.get("protocolVersion")
        version = wanted if wanted in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
        return _ok(msg_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
            "instructions": "Coinnect ranks routes for sending money between currencies. It never executes transfers.",
        })
    if method == "ping":
        return _ok(msg_id, {})
    if method == "tools/list":
        tools = await mcp_server.list_tools()
        return _ok(msg_id, {"tools": [t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in tools]})
    if method == "tools/call":
        name = params.get("name")
        known = {t.name for t in await mcp_server.list_tools()}
        if name not in known:
            return _err(msg_id, -32602, f"Unknown tool: {name}")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _err(msg_id, -32602, "arguments must be an object")
        token = mcp_server.CALLER_HEADERS.set(_caller_headers(request))
        app_token = mcp_server.CALLER_APP.set(request.app)
        try:
            content = await mcp_server.call_tool(name, arguments)
        except Exception:
            logger.exception("mcp tool %s failed", name)
            return _ok(msg_id, {"content": [{"type": "text", "text": "Tool failed."}], "isError": True})
        finally:
            mcp_server.CALLER_HEADERS.reset(token)
            mcp_server.CALLER_APP.reset(app_token)
        return _ok(msg_id, {"content": [c.model_dump(mode="json", by_alias=True, exclude_none=True) for c in content], "isError": False})
    return _err(msg_id, -32601, f"Method not found: {method}")


@router.post("/mcp", include_in_schema=False)
async def mcp_post(request: Request):
    raw = await request.body()
    if len(raw) > MAX_BODY:
        return JSONResponse(_err(None, -32600, "Request too large"), status_code=413)
    try:
        body = json.loads(raw)
    except ValueError:
        return JSONResponse(_err(None, -32700, "Parse error"), status_code=400)

    if isinstance(body, list):
        if not body or len(body) > 20:
            return JSONResponse(_err(None, -32600, "Invalid Request"), status_code=400)
        replies = [r for r in [await _handle(m, request) for m in body] if r is not None]
        if not replies:
            return Response(status_code=202)
        return JSONResponse(replies)

    reply = await _handle(body, request)
    if reply is None:
        return Response(status_code=202)
    return JSONResponse(reply)


@router.api_route("/mcp", methods=["GET", "DELETE"], include_in_schema=False)
async def mcp_no_stream():
    # Stateless server: no SSE stream to open and no session to close (spec: 405 is valid).
    return Response(status_code=405, headers={"Allow": "POST"})


@router.get("/.well-known/mcp/server-card.json", include_in_schema=False)
async def mcp_server_card():
    """MCP server card (SEP-1649 shape): how to reach /mcp and the tools it lists, read from the same list_tools() as tools/list."""
    tools = [{"name": t.name, "description": t.description} for t in await mcp_server.list_tools()]
    return JSONResponse({
        "name": SERVER_INFO["name"],
        "version": SERVER_INFO["version"],
        "description": "Coinnect ranks routes for sending money between currencies. It never executes transfers.",
        "transport": "streamable-http",
        "endpoint": "https://coinnect.bot/mcp",
        "protocolVersions": list(SUPPORTED_VERSIONS),
        "auth": "none",
        "documentation": "https://coinnect.bot/docs",
        "tools": tools,
    })
