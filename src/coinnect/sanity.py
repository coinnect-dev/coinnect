"""Drop edges whose rate is impossible next to a reference mid-market rate.

Crypto exchanges list tokens whose tickers collide with ISO fiat codes
(HTX: MNT is Mantle, SCR is Scroll, SBD is Steem Dollars, TOP, AMD ...).
Without a guard the router treats "USDT->MNT on HTX" as a way to buy
Mongolian tugrik at a rate off by a factor of 1,000.

The guard judges edges whose legs are fiat (stablecoins count as USD) that the
reference has, and coins on which three venues or more agree. The band is wide on
purpose (0.4x-2.5x of the mid): parallel markets (ARS, VES, NGN blue rates)
and the Indian USDT premium stay in; ticker collisions and inverted rates
(errors of 10x or more) go out.
"""
from __future__ import annotations

import logging
import math
import time
from collections import Counter
from statistics import median

import httpx

from coinnect.routing.engine import FIAT_HUBS

logger = logging.getLogger(__name__)

REF_URL = "https://open.er-api.com/v6/latest/USD"
REF_TTL_S = 3600
LOW, HIGH = 0.4, 2.5
STABLE_AS_USD = frozenset({"USDT", "USDC", "DAI", "USDP", "TUSD", "FDUSD", "PYUSD"})

_ref: dict = {"rates": {}, "ts": 0.0}


async def reference_usd_rates(client: httpx.AsyncClient | None = None) -> dict[str, float]:
    """USD-based mid rates, cached for an hour; {} when the reference is down."""
    if _ref["rates"] and time.monotonic() - _ref["ts"] < REF_TTL_S:
        return _ref["rates"]
    own = client is None
    client = client or httpx.AsyncClient(timeout=15)
    try:
        r = await client.get(REF_URL)
        j = r.json()
        if j.get("result") == "success" and isinstance(j.get("rates"), dict):
            _ref["rates"], _ref["ts"] = j["rates"], time.monotonic()
    except Exception as e:  # reference down: the guard steps aside, never blocks
        logger.warning(f"sanity reference unavailable: {e}")
    finally:
        if own:
            await client.aclose()
    return _ref["rates"]


def reference_age_s() -> float | None:
    """Seconds since the open.er-api reference was last read; None when never."""
    return round(time.monotonic() - _ref["ts"]) if _ref["ts"] else None


def _fiat(code: str) -> str | None:
    if code in STABLE_AS_USD:
        return "USD"
    return code if code in FIAT_HUBS else None


def coin_rates(edges: list, usd: dict[str, float]) -> dict[str, float]:
    """Coins per dollar as the venues agree on it: the fiat reference has no BTC or ETH.

    Median of each venue's own median, and only with three venues or more: one that is wrong cannot move it."""
    seen: dict[str, dict[str, list[float]]] = {}
    for e in edges:
        a, b = _fiat(e.from_currency), _fiat(e.to_currency)
        if (a is None) == (b is None) or not usd.get(a or b):
            continue
        coin, per_usd = ((e.from_currency, usd[b] / e.exchange_rate) if a is None
                         else (e.to_currency, usd[a] * e.exchange_rate))
        seen.setdefault(coin, {}).setdefault(e.via, []).append(per_usd)
    return {coin: median(median(v) for v in venues.values()) for coin, venues in seen.items() if len(venues) >= 3}


def verdict(edge, usd: dict[str, float], coins: dict[str, float] | None = None) -> bool | None:
    """True = plausible, False = impossible, None = not judged."""
    if coins:
        usd = usd | coins
    a, b = (_fiat(c) or (c if coins and c in coins else None) for c in (edge.from_currency, edge.to_currency))
    if a is None or b is None:
        return None
    rate = edge.exchange_rate
    if not isinstance(rate, (int, float)) or not math.isfinite(rate) or rate <= 0:
        return False
    if a == b:
        ref = 1.0
    else:
        ra, rb = usd.get(a), usd.get(b)
        if not ra or not rb:
            return None
        ref = rb / ra
    return LOW <= rate / ref <= HIGH


def _is_price(edge) -> bool:
    """A rate above zero and a fee under 100 %, both real numbers. True of any pair, with or without a reference."""
    try:
        return math.isfinite(edge.exchange_rate) and edge.exchange_rate > 0 and 0 <= edge.fee_pct < 100
    except TypeError:
        return False


def filter_insane(edges: list, usd: dict[str, float]) -> tuple[list, Counter]:
    """Return (kept edges, dropped count per provider)."""
    dropped = Counter(e.via for e in edges if not _is_price(e))
    edges = [e for e in edges if _is_price(e)]
    if not usd:
        return edges, dropped
    kept = []
    coins = coin_rates(edges, usd)
    for e in edges:
        if verdict(e, usd, coins) is False:
            dropped[e.via] += 1
        else:
            kept.append(e)
    if dropped:
        logger.info(f"sanity guard dropped {sum(dropped.values())} edges: {dict(dropped.most_common(8))}")
    return kept, dropped
