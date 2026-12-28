"""On-chain swap venues (DEX aggregators) for stablecoin legs: USDC <-> USDT on cheap chains.

A DEX leg is executable only inside a route whose neighbours can move the token to and from the
same chain (see routing/chains.py). Coinnect only compares: nothing here signs or sends a trade.
The user needs their own wallet and pays network gas, which is part of the cost shown.

  Velora (ex-ParaSwap)   https://api.paraswap.io/prices                      Base, Arbitrum, Polygon
  KyberSwap Aggregator   https://aggregator-api.kyberswap.com/<chain>/api/v1/routes   same, second opinion
  Jupiter                https://api.jup.ag/swap/v1/quote                    Solana

All three answer without a key (checked 2026-12-02). Their terms of use were not read by a person:
see TERMS. Off unless COINNECT_DEX=1. A quote is taken at two sizes; the larger one decides the
largest amount the edge accepts (price impact above MAX_IMPACT_PCT drops that size).
"""
import logging
import os
import time

import httpx

from coinnect.routing.engine import Edge

logger = logging.getLogger(__name__)

HEADERS = {"User-Agent": "Coinnect/1.0 (coinnect.bot)", "x-client-id": "coinnect"}
TERMS = {
    "Velora": "https://developers.velora.xyz: keyless prices endpoint, no display terms read by a person. UNCLEAR.",
    "KyberSwap": "https://docs.kyberswap.com: x-client-id header asked for; routes must not be cached longer than 10 s for execution (we only compare). Terms not read. UNCLEAR.",
    "Jupiter": "https://dev.jup.ag: keyless 0.5 req/s on api.jup.ag; terms not read by a person. UNCLEAR.",
}

# token addresses as used in the live quotes of 2026-12-02 (USDC native, USDT as listed by the aggregators)
CHAINS = {
    "base": {"id": 8453, "name": "Base", "USDC": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "USDT": "0xfde4C96c8593536E31F229EA8f37b2ADa2699bb2"},
    "arbitrum": {"id": 42161, "name": "Arbitrum", "USDC": "0xaf88d065e77c8cC2239327C5EDb3A432268e5831", "USDT": "0xFd086bC7CD5C481DCC9C85ebE478A1C0b69FCbb9"},
    "polygon": {"id": 137, "name": "Polygon", "USDC": "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359", "USDT": "0xc2132D05D31c914a87C6611C10748AEb04B58e8F"},
    "solana": {"id": None, "name": "Solana", "USDC": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "USDT": "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"},
}
PAIRS = (("USDC", "USDT"), ("USDT", "USDC"))
SIZES = (1000, 10000)         # USD quoted: the first prices the edge, the second sets how much it accepts
MIN_AMOUNT = 100.0
MAX_IMPACT_PCT = 0.30         # a size whose price impact is above this is not offered
TTL = 600
DECIMALS = 6

_cache: dict = {"edges": [], "ts": 0.0}


def enabled() -> bool:
    return os.environ.get("COINNECT_DEX", "") == "1"


def _f(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def parse_velora(data: dict) -> dict | None:
    r = (data or {}).get("priceRoute") or {}
    out, src = _f(r.get("destAmount")), _f(r.get("srcAmount"))
    if not out or not src:
        return None
    s_usd, d_usd = _f(r.get("srcUSD")), _f(r.get("destUSD"))
    impact = (1 - d_usd / s_usd) * 100 if s_usd and d_usd else 0.0
    return {"amount_in": src / 10 ** DECIMALS, "amount_out": out / 10 ** DECIMALS, "impact_pct": impact,
            "gas_usd": _f(r.get("gasCostUSD")) or 0.0}


def parse_kyber(data: dict) -> dict | None:
    r = ((data or {}).get("data") or {}).get("routeSummary") or {}
    out, src = _f(r.get("amountOut")), _f(r.get("amountIn"))
    if not out or not src:
        return None
    s_usd, d_usd = _f(r.get("amountInUsd")), _f(r.get("amountOutUsd"))
    impact = (1 - d_usd / s_usd) * 100 if s_usd and d_usd else 0.0
    return {"amount_in": src / 10 ** DECIMALS, "amount_out": out / 10 ** DECIMALS, "impact_pct": impact,
            "gas_usd": (_f(r.get("gasUsd")) or 0.0) + (_f(r.get("l1FeeUsd")) or 0.0)}


def parse_jupiter(data: dict) -> dict | None:
    out, src = _f((data or {}).get("outAmount")), _f((data or {}).get("inAmount"))
    if not out or not src:
        return None
    # priceImpactPct is already a percent (0.0000048 means 0.0000048 %); Solana fees are about $0.001
    return {"amount_in": src / 10 ** DECIMALS, "amount_out": out / 10 ** DECIMALS,
            "impact_pct": _f(data.get("priceImpactPct")) or 0.0, "gas_usd": 0.002}


def edge_from_quotes(venue: str, chain: str, a: str, b: str, quotes: dict[int, dict]) -> Edge | None:
    """One edge from the quotes by size. Priced at the smallest size; accepts up to the largest size
    whose price impact is within MAX_IMPACT_PCT. No acceptable size, no edge."""
    ok = {s: q for s, q in quotes.items() if q and q["impact_pct"] <= MAX_IMPACT_PCT and q["amount_in"] > 0}
    if not ok:
        return None
    base = ok[min(ok)]
    rate = base["amount_out"] / base["amount_in"]
    # The quoted amount out already contains the pool fee and the price impact, so the rate carries
    # them; the only cost added on top is network gas (counting the impact again would double it).
    fee = round(base["gas_usd"] / base["amount_in"] * 100, 4)
    name = CHAINS[chain]["name"]
    return Edge(
        from_currency=a, to_currency=b, via=f"{venue} DEX ({name})", fee_pct=fee, estimated_minutes=2,
        instructions=(f"Swap {a} for {b} on {name} with {venue}. Requires your own wallet; you pay network gas "
                      f"(about ${base['gas_usd']:.3f}). Price impact {max(base['impact_pct'], 0):.3f}%. "
                      "Estimate: quoted, not executed; the exchanges' own withdrawal and deposit network fees are not included"),
        exchange_rate=rate, min_amount=MIN_AMOUNT, max_amount=float(max(ok)), network=chain)


async def _get(client: httpx.AsyncClient, url: str, params: dict, headers: dict | None = None):
    r = await client.get(url, params=params, headers=headers)
    r.raise_for_status()
    return r.json()


async def _quote(client, venue: str, chain: str, a: str, b: str, usd: int) -> dict | None:
    t = CHAINS[chain]
    amount = str(usd * 10 ** DECIMALS)
    try:
        if venue == "Velora":
            return parse_velora(await _get(client, "https://api.paraswap.io/prices", {
                "srcToken": t[a], "destToken": t[b], "amount": amount, "srcDecimals": DECIMALS, "destDecimals": DECIMALS,
                "side": "SELL", "network": t["id"], "partner": "coinnect"}))
        if venue == "KyberSwap":
            return parse_kyber(await _get(client, f"https://aggregator-api.kyberswap.com/{chain}/api/v1/routes",
                                          {"tokenIn": t[a], "tokenOut": t[b], "amountIn": amount}))
        return parse_jupiter(await _get(client, "https://api.jup.ag/swap/v1/quote",
                                        {"inputMint": t[a], "outputMint": t[b], "amount": amount, "slippageBps": 50}))
    except Exception as e:  # one pair down must not hide the others
        logger.warning("dex %s %s %s->%s %s failed: %s", venue, chain, a, b, usd, e)
        return None


async def get_dex_edges() -> list[Edge]:
    if not enabled():
        return []
    now = time.monotonic()
    if _cache["edges"] and now - _cache["ts"] < TTL:
        return _cache["edges"]
    import asyncio
    edges: list[Edge] = []
    async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
        for chain in CHAINS:
            venues = ("Jupiter",) if chain == "solana" else ("Velora", "KyberSwap")
            for venue in venues:
                for a, b in PAIRS:
                    quotes = {}
                    for usd in SIZES:
                        quotes[usd] = await _quote(client, venue, chain, a, b, usd)
                        await asyncio.sleep(2.0 if venue == "Jupiter" else 0.3)  # Jupiter keyless: 0.5 req/s
                    e = edge_from_quotes(venue, chain, a, b, quotes)
                    if e:
                        edges.append(e)
    if edges:
        _cache["edges"], _cache["ts"] = edges, now
        return edges
    # every call failed: keep the last answer for one hour at most, never longer
    return _cache["edges"] if now - _cache["ts"] < 3600 else []
