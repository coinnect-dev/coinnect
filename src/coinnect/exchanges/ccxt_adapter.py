"""
CCXT adapter — fetches live rates from crypto exchanges.
Converts them into Edge objects for the routing engine.
"""

import asyncio
import logging
from datetime import datetime, UTC

import ccxt.async_support as ccxt

from coinnect.routing.engine import Edge
from coinnect.routing.venue_terms import BITSO_TAKER_PCT, kraken_fee_pct

logger = logging.getLogger(__name__)


async def _whitebit_tickers(exchange) -> dict[str, dict]:
    """WhiteBIT's v4 ticker (the one ccxt reads) has no bid or ask; its public v1 ticker has both."""
    data = await exchange.fetch("https://whitebit.com/api/v1/public/tickers")
    return {
        pair.replace("_", "/"): {"bid": float(row["ticker"]["bid"]), "ask": float(row["ticker"]["ask"])}
        for pair, row in data["result"].items()
        if not pair.endswith("_PERP")
    }


# Exchanges we support at launch
# Note: only exchanges where ccxt.fetchTickers() works reliably
SUPPORTED_EXCHANGES = {
    # Tier 1 — Global majors
    "kraken":   {"class": ccxt.kraken,   "fee_pct": 0.80, "pair_fee": kraken_fee_pct},
    "binance":  {"class": ccxt.binance,  "fee_pct": 0.10},
    # coinbase: moved to direct_api_adapter (fetchTickers returns None bid/ask)
    "okx":      {"class": ccxt.okx,      "fee_pct": 0.10},
    # bybit answers perpetuals unless told otherwise, and those are skipped below: ask for spot
    "bybit":    {"class": ccxt.bybit,    "fee_pct": 0.10,
                 "options": {"defaultType": "spot", "fetchMarkets": {"types": ["spot"]}}},
    "kucoin":   {"class": ccxt.kucoin,   "fee_pct": 0.10},
    "gate":     {"class": ccxt.gate,     "fee_pct": 0.20, "market_fee": True},
    "bitget":   {"class": ccxt.bitget,   "fee_pct": 0.20, "market_fee": True},
    "mexc":     {"class": ccxt.mexc,     "fee_pct": 0.08, "market_fee": True},  # 0 % is the maker fee
    "htx":      {"class": ccxt.htx,      "fee_pct": 0.20},
    "cryptocom": {"class": ccxt.cryptocom, "fee_pct": 0.40},
    # Tier 2 — Regional (unlock local fiat pairs)
    "luno":           {"class": ccxt.luno,           "fee_pct": 0.10},  # ZAR, NGN, IDR, MYR
    "bitstamp":       {"class": ccxt.bitstamp,       "fee_pct": 0.50},  # EUR, USD
    # gemini, bithumb, bitflyer: moved to direct_api_adapter (fetchTickers returns None bid/ask)
    "btcturk":        {"class": ccxt.btcturk,        "fee_pct": 0.25},  # TRY (Turkey)
    # independentreserve: moved to direct_api_adapter (fetchTickers returns None bid/ask)
    "whitebit":       {"class": ccxt.whitebit,       "fee_pct": 0.10, "tickers": _whitebit_tickers},  # EUR
    # 30-nov-2026: public market data through ccxt, same footing as the exchanges above. Checked by
    # fetchTickers() (bid and ask on 435 of 436 and 445 of 446 markets). Fees are base-tier taker.
    "bitvavo":        {"class": ccxt.bitvavo,        "fee_pct": 0.25},  # EUR (Netherlands)
    "indodax":        {"class": ccxt.indodax,        "fee_pct": 0.51},  # IDR (Indonesia)
    # exmo removed — primarily serves sanctioned RUB market
    # bitso, mercado: fetchTickers() not supported by CCXT — handled in direct_api_adapter
}

# Stablecoin used as routing intermediary
BRIDGE = "USDC"

# Cache: edges refreshed every 5 minutes
_cache: dict = {"edges": [], "updated_at": None}
CACHE_TTL_SECONDS = 180

# At most this many exchanges are refreshed at once. Each one parses its whole
# market list (tens of MB, up to ~150 MB for the big multi-market ones), so
# sixteen at once put the resident peak near 500 MB while three at once peak
# near 330 MB and add about 6 s to a 5 minute cycle (measured 2026-11-29,
# scripts/bench_ccxt_memory.py). 2 would peak at 295 MB but take 19 s.
MAX_CONCURRENT_EXCHANGES = 3

# Strong refs so the background reapers below aren't garbage-collected mid-run.
_reapers: set[asyncio.Task] = set()


async def _reap_stray_session(exchange) -> None:
    """Close aiohttp sessions reopened by requests ccxt left running.

    Some exchanges (bybit) load markets with an asyncio.gather of several
    requests (spot/linear/inverse/option). When one fails the gather raises
    but its siblings keep running, and the first to reach ``fetch()`` after
    our ``close()`` opens a brand-new session that nobody closes — logged as
    "Unclosed client session". Watch for one request timeout and close any
    session that reappears.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + exchange.timeout / 1000 + 5
    try:
        while loop.time() < deadline:
            await asyncio.sleep(0.5)
            if exchange.session is not None:
                await exchange.close()
    finally:
        # Also on cancellation (shutdown): never leave a session behind.
        if exchange.session is not None:
            await asyncio.shield(exchange.close())


async def _close_exchange(exchange, failed: bool) -> None:
    """Close the exchange; after a failure, also reap stray sessions in background."""
    await exchange.close()
    if failed:
        task = asyncio.create_task(_reap_stray_session(exchange))
        _reapers.add(task)
        task.add_done_callback(_reapers.discard)


async def shutdown_reapers() -> None:
    """Cancel pending reapers on shutdown; each closes its session on the way out."""
    for task in list(_reapers):
        task.cancel()
    await asyncio.gather(*_reapers, return_exceptions=True)


def _pair_fee(exchange, config: dict, symbol: str) -> float:
    """Taker fee in percent: per market where the exchange publishes it (``market_fee``), else the table's.

    ``market_fee`` is only set for exchanges whose own market list carries the fee; for the rest
    ccxt fills in a default of its own, which proves nothing."""
    if "pair_fee" in config:
        return config["pair_fee"](*symbol.split("/", 1))
    if config.get("market_fee"):
        taker = ((getattr(exchange, "markets", None) or {}).get(symbol) or {}).get("taker")
        if isinstance(taker, (int, float)) and 0 <= taker < 0.05:
            return round(taker * 100, 4)
    return config["fee_pct"]


async def fetch_edges_from_exchange(name: str, config: dict) -> list[Edge]:
    """Fetch available conversion edges from a single exchange."""
    edges = []
    # A new instance each cycle on purpose: keeping parsed markets around costs ~300 MB
    # of RSS and saves only ~1 s of CPU per refresh (measured 2026-11-02).
    exchange = config["class"]({"enableRateLimit": True, "options": config.get("options", {})})
    failed = False

    try:
        tickers = await (config["tickers"](exchange) if "tickers" in config else exchange.fetch_tickers())
        for symbol, ticker in tickers.items():
            # "BTC/USDT:USDT" is a perpetual, not a way to move money.
            if "/" not in symbol or ":" in symbol:
                continue
            base, quote = symbol.split("/", 1)
            bid = ticker.get("bid")
            ask = ticker.get("ask")
            if not bid or not ask:
                continue

            spread_pct = ((ask - bid) / ask) * 100
            total_cost = round(_pair_fee(exchange, config, symbol) + spread_pct, 3)
            minutes = 10 if name in ("binance", "kraken") else 20

            # base → quote  (sell base at bid price)
            edges.append(Edge(
                from_currency=base,
                to_currency=quote,
                via=name.capitalize(),
                fee_pct=total_cost,
                estimated_minutes=minutes,
                instructions=f"Sell {base} for {quote} on {name.capitalize()}",
                exchange_rate=bid,
            ))
            # quote → base  (buy base at ask price → 1 quote buys 1/ask base)
            edges.append(Edge(
                from_currency=quote,
                to_currency=base,
                via=name.capitalize(),
                fee_pct=total_cost,
                estimated_minutes=minutes,
                instructions=f"Buy {base} with {quote} on {name.capitalize()}",
                exchange_rate=1.0 / ask,
            ))
    except Exception as e:
        failed = True
        logger.warning(f"Failed to fetch from {name}: {e}")
    except BaseException:  # cancelled mid-fetch: siblings may still be running
        failed = True
        raise
    finally:
        await _close_exchange(exchange, failed)

    return edges


async def get_bitso_edges() -> list[Edge]:
    """Bitso: fetch specific MXN pairs manually (fetchTickers not supported)."""
    edges = []
    pairs = [(s, BITSO_TAKER_PCT["MXN"]) for s in ("BTC/MXN", "ETH/MXN", "USDC/MXN", "USDT/MXN")]
    exchange = ccxt.bitso({"enableRateLimit": True})
    try:
        for symbol, fee in pairs:
            try:
                ticker = await exchange.fetch_ticker(symbol)
                bid, ask = ticker.get("bid"), ticker.get("ask")
                if bid and ask:
                    base, quote = symbol.split("/")
                    spread_pct = ((ask - bid) / ask) * 100
                    total = round(fee + spread_pct, 3)
                    edges += [
                        Edge(base, quote, "Bitso", total, 15,
                             f"Sell {base} for MXN on Bitso — withdraw via SPEI to any Mexican bank (CLABE)",
                             exchange_rate=bid),
                        Edge(quote, base, "Bitso", total, 15,
                             f"Buy {base} with MXN on Bitso",
                             exchange_rate=1.0/ask),
                    ]
            except Exception:
                pass
    finally:
        await exchange.close()
    return edges


async def get_all_edges(force_refresh: bool = False) -> list[Edge]:
    """Return cached edges, refreshing if stale."""
    now = datetime.now(UTC).timestamp()
    updated = _cache["updated_at"]

    if not force_refresh and updated and (now - updated) < CACHE_TTL_SECONDS:
        return _cache["edges"]

    logger.info("Refreshing exchange rates...")
    gate = asyncio.Semaphore(MAX_CONCURRENT_EXCHANGES)

    async def _limited(name: str, config: dict) -> list[Edge]:
        async with gate:
            return await fetch_edges_from_exchange(name, config)

    tasks = [
        _limited(name, config) for name, config in SUPPORTED_EXCHANGES.items()
    ] + [get_bitso_edges()]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    edges = []
    for result in results:
        if isinstance(result, list):
            edges.extend(result)

    _cache["edges"] = edges
    _cache["updated_at"] = now
    logger.info(f"Loaded {len(edges)} edges from {len(SUPPORTED_EXCHANGES)+1} exchanges")
    return edges
