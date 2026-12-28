"""
Coinnect MCP Server — exposes routing tools to AI agents.

Run standalone:
    python -m coinnect.mcp_server          # stdio transport (Claude Desktop / Claude Code)

Tools:
    coinnect_quote          — ranked routes between two currencies
    coinnect_corridors      — list supported currency pairs
    coinnect_explain_route  — natural language explanation of a route
    coinnect_payment_route  — optimal payment protocol for agent-to-API transactions
"""

import asyncio
import contextvars
import json
import sys
import os
from typing import Any

import httpx
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Default API base: localhost when running alongside the FastAPI server,
# or override via COINNECT_API env var.
API_BASE = os.environ.get("COINNECT_API", "http://localhost:8100").rstrip("/")

app = Server("coinnect")

# Headers of the remote caller (set by coinnect.mcp_http) so the tool's call to /v1 is
# rate-limited per caller, not as one shared loopback client. Empty for stdio.
CALLER_HEADERS: contextvars.ContextVar[dict] = contextvars.ContextVar("coinnect_mcp_caller_headers", default={})


# When set (hosted /mcp), tool calls reach /v1 in-process through this ASGI app instead of a
# socket: the API binds to the tailnet address, so http://localhost:8100 is not reachable.
CALLER_APP: contextvars.ContextVar = contextvars.ContextVar("coinnect_mcp_caller_app", default=None)


def _http(timeout: float) -> httpx.AsyncClient:
    app_ = CALLER_APP.get()
    if app_ is None:
        return httpx.AsyncClient(timeout=timeout, headers=CALLER_HEADERS.get())
    return httpx.AsyncClient(timeout=timeout, headers=CALLER_HEADERS.get(), transport=httpx.ASGITransport(app=app_))


def _base() -> str:
    return "http://coinnect.internal" if CALLER_APP.get() is not None else API_BASE


def _decorator(name: str):
    """The SDK decorator, or a no-op where this mcp version moved handlers into the
    constructor (mcp 2.x). The decorated functions stay callable either way, which is
    what the hosted /mcp endpoint (coinnect.mcp_http) uses."""
    return getattr(app, name, lambda: (lambda f: f))


# ── Tool definitions ────────────────────────────────────────────────────────


@_decorator("list_tools")()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="coinnect_quote",
            description=(
                "Find the cheapest and fastest routes to send money between any two currencies. "
                "Returns ranked routes with total fees, exchange rates, transfer time, and "
                "step-by-step instructions. Each route may combine multiple exchanges. "
                "Coinnect never executes transfers — it only shows you the path. "
                "Currencies: USD, EUR, GBP, MXN, BRL, ARS, COP, PEN, NGN, KES, GHS, "
                "PHP, INR, IDR, VND, THB, PKR, USDC, USDT, BTC, ETH, and more."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "from_currency": {
                        "type": "string",
                        "description": "Source currency ISO 4217 code (e.g. USD, EUR, MXN) or crypto ticker (USDC, BTC)"
                    },
                    "to_currency": {
                        "type": "string",
                        "description": "Destination currency ISO 4217 code (e.g. NGN, PHP, BRL) or crypto ticker"
                    },
                    "amount": {
                        "type": "number",
                        "description": "Amount to send in from_currency (e.g. 500)"
                    }
                },
                "required": ["from_currency", "to_currency", "amount"]
            }
        ),
        Tool(
            name="coinnect_corridors",
            description=(
                "List the most commonly used currency corridors supported by Coinnect. "
                "Useful before calling coinnect_quote to check if a pair is likely to have routes."
            ),
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="coinnect_verify",
            description=(
                "Report a real exchange rate you observed at a provider. "
                "This helps Coinnect calibrate estimated rates toward real values. "
                "You can earn quest rewards for verified reports."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "from_currency": {
                        "type": "string",
                        "description": "Source currency code (e.g. USD, EUR)"
                    },
                    "to_currency": {
                        "type": "string",
                        "description": "Destination currency code (e.g. MXN, NGN)"
                    },
                    "provider": {
                        "type": "string",
                        "description": "Name of the exchange or provider where you observed the rate"
                    },
                    "rate": {
                        "type": "number",
                        "description": "The exchange rate you observed"
                    },
                    "fee_pct": {
                        "type": "number",
                        "description": "The fee percentage if known"
                    }
                },
                "required": ["from_currency", "to_currency", "provider", "rate"]
            }
        ),
        Tool(
            name="coinnect_quests",
            description=(
                "List open rate verification bounties. Coinnect creates quests for corridors "
                "where it needs real rate data. Complete quests by verifying rates via "
                "coinnect_verify and earn rewards."
            ),
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="coinnect_explain_route",
            description=(
                "Given a quote result from coinnect_quote, explain the best route in plain language. "
                "Describes each step, why this route is optimal, and what the sender and recipient need to do."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "from_currency": {"type": "string", "description": "Source currency"},
                    "to_currency": {"type": "string", "description": "Destination currency"},
                    "amount": {"type": "number", "description": "Amount in source currency"},
                    "route": {
                        "type": "object",
                        "description": "A single route object from coinnect_quote response"
                    }
                },
                "required": ["from_currency", "to_currency", "amount", "route"]
            }
        ),
        Tool(
            name="coinnect_payment_route",
            description=(
                "Given a payment context (amount, frequency, available methods), return the optimal "
                "MPP (Machine Payment Protocol, mpp.dev) method for an agent-to-API transaction. "
                "Works for any API that takes MPP. Coinnect itself charges nothing today: its MPP support "
                "is switched off and past the free quota it answers 402 with how to get a free key."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "amount_usd": {
                        "type": "number",
                        "description": "Payment amount in USD (e.g. 0.0001 for a Tempo micropayment, 1.00 for Stripe)"
                    },
                    "frequency": {
                        "type": "string",
                        "enum": ["one-off", "session", "streaming"],
                        "description": "How often payments will be made: one-off, session, or streaming"
                    },
                    "available_methods": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "What the agent can pay with. Options: usdc_tempo, fiat_card, free_tier. Legacy 'usdc_base' is treated as usdc_tempo. Default: all."
                    },
                    "recipient_accepts": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "What the server accepts. Options: mpp, free_tier. Legacy 'x402' is treated as mpp. Default: [free_tier], which is what Coinnect takes."
                    }
                },
                "required": ["amount_usd", "frequency"]
            }
        ),
    ]


# ── Tool handlers ───────────────────────────────────────────────────────────


@_decorator("call_tool")()
async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
    if name == "coinnect_quote":
        return await _handle_quote(arguments)
    elif name == "coinnect_corridors":
        return await _handle_corridors()
    elif name == "coinnect_verify":
        return await _handle_verify(arguments)
    elif name == "coinnect_quests":
        return await _handle_quests()
    elif name == "coinnect_explain_route":
        return [TextContent(type="text", text=_explain_route(arguments))]
    elif name == "coinnect_payment_route":
        return [TextContent(type="text", text=json.dumps(_compute_payment_route(arguments), indent=2))]
    else:
        return [TextContent(type="text", text=f"Unknown tool: {name}")]


async def _handle_quote(args: dict) -> list[TextContent]:
    from_c = str(args.get("from_currency", "")).upper()
    to_c = str(args.get("to_currency", "")).upper()
    amount = float(args.get("amount", 0))

    if not from_c or not to_c or amount <= 0:
        return [TextContent(type="text", text="Error: from_currency, to_currency, and amount > 0 are required.")]

    try:
        async with _http(30) as client:
            r = await client.get(f"{_base()}/v1/quote", params={"from": from_c, "to": to_c, "amount": amount})

        if r.status_code == 404:
            data = r.json()
            return [TextContent(type="text", text=f"No routes found for {from_c} → {to_c}. {data.get('detail', '')}")]
        if r.status_code != 200:
            return [TextContent(type="text", text=f"API error {r.status_code}: {r.text[:200]}")]

        data = r.json()
        routes = data.get("routes", [])

        if not routes:
            return [TextContent(type="text", text=f"No routes found for {from_c} → {to_c}.")]

        # Format output for LLM consumption
        lines = [
            f"Coinnect quote: {from_c} {amount:,.2f} → {to_c}",
            f"Generated at: {data['generated_at']}",
            f"Found {len(routes)} route(s):",
            ""
        ]

        for r_obj in routes:
            lines.append(f"[{r_obj['rank']}] {r_obj['label']}")
            lines.append(f"  Fee: {r_obj['total_cost_pct']}% · Time: {_fmt_time(r_obj['total_time_minutes'])}")
            lines.append(f"  You send: {from_c} {r_obj['you_send']:,.2f}")
            lines.append(f"  They receive: {to_c} {r_obj['they_receive']:,.2f}")
            for step in r_obj["steps"]:
                lines.append(f"  Step {step['step']}: {step['from_currency']} → {step['to_currency']} via {step['via']} ({step['fee_pct']}% · {_fmt_time(step['estimated_minutes'])})")
                if step.get("instructions"):
                    lines.append(f"    → {step['instructions']}")
            lines.append("")

        # Append raw JSON for agents that want to parse it
        lines.append("--- Raw JSON ---")
        lines.append(json.dumps(data, indent=2))

        return [TextContent(type="text", text="\n".join(lines))]

    except httpx.ConnectError:
        return [TextContent(type="text", text=f"Could not connect to Coinnect API at {API_BASE}. Is the server running?")]
    except Exception as e:
        return [TextContent(type="text", text=f"Error fetching quote: {e}")]


async def _handle_corridors() -> list[TextContent]:
    try:
        async with _http(10) as client:
            r = await client.get(f"{_base()}/v1/corridors")

        if r.status_code != 200:
            return [TextContent(type="text", text=f"API error {r.status_code}")]

        data = r.json()
        lines = ["Supported currency corridors:", ""]
        for c in data.get("corridors", []):
            via = ", ".join(c.get("via", []))
            lines.append(f"  {c['from']} → {c['to']}  (via {via})")

        lines += [
            "",
            "Note: Coinnect can route any pair reachable through a chain of supported exchanges.",
            "Use coinnect_quote to find routes for any pair not listed here."
        ]
        return [TextContent(type="text", text="\n".join(lines))]

    except Exception as e:
        return [TextContent(type="text", text=f"Error fetching corridors: {e}")]


async def _handle_verify(args: dict) -> list[TextContent]:
    from_c = str(args.get("from_currency", "")).upper()
    to_c = str(args.get("to_currency", "")).upper()
    provider = str(args.get("provider", ""))
    rate = float(args.get("rate", 0))
    fee_pct = args.get("fee_pct")

    if not from_c or not to_c or not provider or rate <= 0:
        return [TextContent(type="text", text="Error: from_currency, to_currency, provider, and rate > 0 are required.")]

    try:
        payload = {
            "from_currency": from_c,
            "to_currency": to_c,
            "provider": provider,
            "rate": rate,
        }
        if fee_pct is not None:
            payload["fee_pct"] = float(fee_pct)

        async with _http(15) as client:
            r = await client.post(f"{_base()}/v1/verify", json=payload)

        if r.status_code != 200:
            return [TextContent(type="text", text=f"API error {r.status_code}: {r.text[:200]}")]

        data = r.json()
        report_id = data.get("report_id", "?")
        return [TextContent(type="text", text=(
            f"Rate report submitted successfully (report #{report_id}).\n"
            f"  {from_c} -> {to_c} via {provider}: rate={rate}"
            + (f", fee={fee_pct}%" if fee_pct else "")
            + "\n\nCheck /v1/quests to see if this qualifies for a bounty reward."
        ))]
    except httpx.ConnectError:
        return [TextContent(type="text", text=f"Could not connect to Coinnect API at {API_BASE}. Is the server running?")]
    except Exception as e:
        return [TextContent(type="text", text=f"Error submitting rate report: {e}")]


async def _handle_quests() -> list[TextContent]:
    try:
        async with _http(10) as client:
            r = await client.get(f"{_base()}/v1/quests")

        if r.status_code != 200:
            return [TextContent(type="text", text=f"API error {r.status_code}")]

        data = r.json()
        quests = data.get("quests", [])

        if not quests:
            return [TextContent(type="text", text="No open quests right now. Check back later!")]

        lines = [
            f"Open quests ({len(quests)} available):",
            "",
            "Complete a quest by reporting the real rate at the listed provider using coinnect_verify.",
            ""
        ]
        for q in quests:
            lines.append(
                f"  Quest #{q['id']}: {q['from_currency']} -> {q['to_currency']} via {q['provider']} "
                f"(reward: ${q['reward_usd']:.3f})"
            )

        lines += [
            "",
            "How to claim:",
            "  1. Use coinnect_verify to report the real rate for the corridor+provider",
            "  2. POST /v1/quests/{quest_id}/claim?report_id={your_report_id}",
        ]
        return [TextContent(type="text", text="\n".join(lines))]

    except Exception as e:
        return [TextContent(type="text", text=f"Error fetching quests: {e}")]


def _explain_route(args: dict) -> str:
    from_c = str(args.get("from_currency", "")).upper()
    to_c = str(args.get("to_currency", "")).upper()
    amount = float(args.get("amount", 0))
    route = args.get("route", {})

    if not route:
        return "No route provided."

    label = route.get("label", "")
    cost_pct = route.get("total_cost_pct", 0)
    minutes = route.get("total_time_minutes", 0)
    they_receive = route.get("they_receive", 0)
    steps = route.get("steps", [])

    fee_usd_equiv = amount * cost_pct / 100
    exchanges = list(dict.fromkeys(s["via"] for s in steps))

    lines = [
        f"Route explanation: {label} — {from_c} {amount:,.2f} → {to_c}",
        "",
        f"This route sends {from_c} {amount:,.2f} and delivers {to_c} {they_receive:,.2f} "
        f"to the recipient, with a total cost of {cost_pct}% (~{from_c} {fee_usd_equiv:.2f} in fees). "
        f"Expected transfer time: {_fmt_time(minutes)}.",
        "",
        "How it works, step by step:",
    ]

    for step in steps:
        who = "Sender" if step["step"] < len(steps) else "Recipient"
        lines.append(
            f"  {step['step']}. {step['instructions']} "
            f"(fee: {step['fee_pct']}%, ~{_fmt_time(step['estimated_minutes'])})"
        )

    lines += [
        "",
        f"Exchanges used: {', '.join(exchanges)}",
        "",
        "Why this route?",
    ]

    if label == "Cheapest":
        lines.append(
            f"This is the lowest-fee path currently available for {from_c} → {to_c}. "
            f"It routes through {' and '.join(exchanges)} to minimize the total percentage lost to fees and spread."
        )
    elif label == "Fastest":
        lines.append(
            f"This is the fastest path currently available, estimated to arrive in {_fmt_time(minutes)}. "
            f"Speed comes at a slightly higher fee ({cost_pct}%) compared to the cheapest option."
        )
    elif label == "Balanced":
        lines.append(
            f"This route balances cost and speed — it's not the absolute cheapest or fastest, "
            f"but offers a good trade-off: {cost_pct}% fee in {_fmt_time(minutes)}."
        )
    else:
        lines.append(
            f"This is an alternative path with {cost_pct}% total fees and {_fmt_time(minutes)} estimated time."
        )

    lines += [
        "",
        "Important: Coinnect only shows you the route. Each exchange handles its own KYC and execution.",
        "Coinnect never holds your funds.",
    ]

    return "\n".join(lines)


def _compute_payment_route(args: dict) -> dict:
    """Core routing logic for MPP payment method selection.

    Generic: it picks a method for an API that takes MPP (Machine Payment Protocol,
    mpp.dev), from what the agent can pay with, the amount and the call frequency.
    Coinnect itself charges nothing today, so without ``recipient_accepts`` the
    answer is the free tier.
    """
    amount = float(args.get("amount_usd", 0))
    frequency = str(args.get("frequency", "one-off"))
    available = args.get("available_methods") or [
        "usdc_tempo", "fiat_card", "free_tier"
    ]
    recipient = args.get("recipient_accepts") or ["free_tier"]   # what Coinnect itself takes today

    available = [m.lower() for m in available]
    recipient = [r.lower() for r in recipient]
    # Backwards compat: callers passing legacy values are treated as MPP / Tempo.
    if "x402" in recipient and "mpp" not in recipient:
        recipient.append("mpp")
    if "usdc_base" in available and "usdc_tempo" not in available:
        available.append("usdc_tempo")

    has_usdc_tempo = "usdc_tempo" in available
    has_fiat = "fiat_card" in available
    accepts_mpp = "mpp" in recipient
    accepts_free = "free_tier" in recipient

    # Server-side prices come from the mpp_middleware defaults; keep in sync.
    tempo_price = 0.0001
    stripe_price = 1.00

    tempo_option = {
        "protocol": "mpp",
        "method": "tempo",
        "chain": "Tempo Moderato testnet (chain 42431) — mainnet (4217) when ready",
        "currency": "USDC (pathUSD on testnet)",
        "price_per_request": tempo_price,
        "total_cost": round(max(amount, tempo_price), 6),
        "latency": "<1s",
        "setup_required": "EVM wallet with Tempo USDC",
        "note": "Per-request settlement; sub-cent gas. Recommended for micropayments and streaming.",
    }
    stripe_option = {
        "protocol": "mpp",
        "method": "stripe",
        "chain": "Stripe Business Network",
        "currency": "USD (card)",
        "price_per_request": stripe_price,
        "total_cost": round(max(amount, stripe_price), 6),
        "latency": "~1-2s",
        "setup_required": "Stripe SPT-compatible client",
        "note": (
            f"Per-request charge; Stripe per-charge minimum sets a {stripe_price} USD floor "
            f"so this is not viable below that. Use for premium quotes or batched calls."
        ),
    }
    free_option = {
        "protocol": "free_tier",
        "method": None,
        "chain": None,
        "currency": None,
        "price_per_request": 0,
        "total_cost": 0,
        "latency": "instant",
        "setup_required": "None (or X-Api-Key header for higher quota)",
        "note": "20 req/day / 50/hr anonymous · 1,000/day with free API key · 5,000/day agent key",
    }

    recommended = None
    alternatives: list[dict] = []
    notes: list[str] = []

    if not accepts_mpp and accepts_free:
        recommended = free_option
        notes.append("The recipient charges nothing for this (Coinnect today): use the free tier.")
        return {"recommended": recommended, "alternatives": [], "analysis": " ".join(notes)}

    tempo_viable = accepts_mpp and has_usdc_tempo
    stripe_viable = accepts_mpp and has_fiat and amount <= stripe_price * 50  # arbitrary upper bound

    if tempo_viable:
        recommended = tempo_option
        if stripe_viable and amount >= stripe_price:
            alternatives.append(stripe_option)
        notes.append(
            f"Recommending MPP/tempo at {tempo_price} USDC/req — cheapest rail, per-request settle, no session setup."
        )
    elif stripe_viable:
        recommended = stripe_option
        notes.append(
            f"Recommending MPP/stripe at {stripe_price} USD/req — agent has no Tempo USDC. "
            f"Note: minimum charge applies; cheaper rails require Tempo USDC."
        )
    elif accepts_free:
        recommended = free_option
        notes.append(
            "No compatible MPP method between agent and server. Falling back to free tier."
        )
    else:
        return {
            "error": "No compatible payment method between agent and recipient.",
            "available_methods": available,
            "recipient_accepts": recipient,
        }

    if accepts_free and recommended is not free_option:
        alternatives.append(free_option)

    if frequency in ("session", "streaming") and recommended is tempo_option:
        notes.append(
            "Streaming-friendly: per-request Tempo settles are sub-cent; session/channel mode "
            "will be added when pympp ships SessionIntent."
        )

    return {
        "recommended": recommended,
        "alternatives": alternatives,
        "analysis": " ".join(notes),
    }


def _fmt_time(minutes: int) -> str:
    if minutes < 60:
        return f"~{minutes}m"
    h = minutes // 60
    m = minutes % 60
    return f"~{h}h {m}m" if m else f"~{h}h"


# ── Entry point ─────────────────────────────────────────────────────────────


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


def run() -> None:
    """Console script `coinnect-mcp` (main is a coroutine, a script needs a plain function)."""
    asyncio.run(main())


if __name__ == "__main__":
    run()
