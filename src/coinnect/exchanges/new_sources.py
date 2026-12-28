"""Sources added 2026-11-29 after the source review (docs/SOURCES-REVIEW-20261129 in the review page).

All are free, keyless public endpoints. They stay OFF unless COINNECT_NEW_SOURCES=1,
because two of their terms are not yet read by a person (see TERMS below). The flag is
read at call time, so turning it on needs a restart only for the refresher to pick it up.

  Frankfurter v2 central banks   official reference rates (Banxico FIX, BanRep, BCCh, BCP, BCU, BCCR)
  Mercado Bitcoin (BR)           USDC/BRL and USDT/BRL with PIX on-ramp
  Bank of Canada Valet           official USD/CAD
  CriptoYa regional              USDT quotes by exchange for MXN, BRL, COP, CLP, PEN (fees included in totalAsk/totalBid)
  Foxbit (BR)                    USDT/BRL and USDC/BRL books
  Coins.ph (PH)                  USDT/PHP book
  Bitso extra books              stablecoin and USD books beyond the ccxt ones (MXN, ARS, COP)
  OKX P2P (AR, VE)               public C2C order book, USDT/ARS and USDT/VES premiums beyond Binance P2P
"""

import logging
import os
import time

import httpx

from coinnect.routing.engine import Edge
from coinnect.routing.venue_terms import (
    BITSO_TAKER_DEFAULT, BITSO_TAKER_PCT, CRIPTOYA_MAX_USDT, CRIPTOYA_QUOTED_USDT, FOXBIT_TAKER_PCT, MERCADO_TAKER_PCT,
)

logger = logging.getLogger(__name__)

HEADERS = {"User-Agent": "Coinnect/1.0 (coinnect.bot)"}

# What is known about each provider's terms, for the owner (a legal point, not decided here).
TERMS = {
    "Frankfurter (central banks)": "Frankfurter: open source, no key. Each central bank keeps its own terms; Banxico terms page returned 404 on 2026-11-29. UNCLEAR.",
    "Mercado Bitcoin (BR)": "Market data endpoint is keyless; terms page https://www.mercadobitcoin.com.br/info/termos-e-condicoes not read. UNCLEAR.",
    "Bank of Canada (CA)": "https://www.bankofcanada.ca/terms/ : free to use, copy, distribute, with attribution to the Bank of Canada. CLEAR (attribution shown in the instructions).",
    "CriptoYa (regional)": "CriptoYa has NO written terms; ask contacto@criptoya.com before enabling in production. UNCLEAR.",
    "Foxbit (BR)": "Public market data endpoint is keyless; terms not read by a person. UNCLEAR.",
    "Coins.ph (PH)": "Public market data endpoint is keyless; terms not read by a person. UNCLEAR.",
    "OKX P2P (AR/VE)": "Anonymous public C2C order book endpoint, accepted by the owner through the source radar; terms page not read by a person. UNCLEAR.",
    "Bitso (extra books)": "Public ticker endpoint is keyless; terms not read by a person. UNCLEAR.",
}

FRANKFURTER_URL = "https://api.frankfurter.dev/v2/rates"
# Central banks Frankfurter v2 serves for the Latin America corridors we care about.
CENTRAL_BANKS = {"BANXICO": "Banxico FIX (MX)", "BANREP": "BanRep (CO)", "BCCH": "BCCh (CL)",
                 "BCP": "BCP (PY)", "BCU": "BCU (UY)", "BCCR": "BCCR (CR)"}
MERCADO_URL = "https://api.mercadobitcoin.net/api/v4/tickers"
MERCADO_FEE_PCT = MERCADO_TAKER_PCT  # the spread is added from bid/ask
BOC_URL = "https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json"

CRIPTOYA_URL = "https://criptoya.com/api/usdt/{fiat}/" + str(CRIPTOYA_QUOTED_USDT)
CRIPTOYA_FIATS = ("MXN", "BRL", "COP", "CLP", "PEN")
CRIPTOYA_OUTLIER_PCT = 3.0  # an exchange more than this far from the median is a stale or fat-finger quote
FOXBIT_URL = "https://api.foxbit.com.br/rest/v3/markets/ticker/24hr"
FOXBIT_MARKETS = {"usdtbrl": ("USDT", "BRL"), "usdcbrl": ("USDC", "BRL")}
COINSPH_URL = "https://api.pro.coins.ph/openapi/quote/v1/ticker/bookTicker"
COINSPH_SYMBOLS = {"USDTPHP": ("USDT", "PHP")}
BITSO_URL = "https://api.bitso.com/v3/ticker/"
BITSO_BASES = frozenset({"usd", "usdt", "usdc", "dai"})
BITSO_QUOTES = frozenset({"mxn", "ars", "cop", "brl"})
OKX_P2P_URL = "https://www.okx.com/v3/c2c/tradingOrders/books"
OKX_P2P_FIATS = ("ARS", "VES")
OKX_P2P_TOP = 5  # median of the best five ads, same rule as the Binance P2P adapter
# Book fees are not added where the tier was not read: only the bid/ask spread counts, said in the instructions.

TTL = 3600
MERCADO_TTL = 180
_cache: dict[str, dict] = {k: {"edges": [], "ts": 0.0}
                          for k in ("frankfurter", "mercado", "boc", "criptoya", "foxbit", "coinsph", "bitso", "okx_p2p")}


def enabled() -> bool:
    return os.environ.get("COINNECT_NEW_SOURCES", "") == "1"


def frankfurter_edges_from(rows: list[dict], provider: str) -> list[Edge]:
    """One reference edge USD -> quote per row. A reference rate is not a way to move money (fee 0)."""
    name = CENTRAL_BANKS.get(provider, provider)
    edges = []
    for r in rows:
        rate = r.get("rate")
        if not rate or rate <= 0:
            continue
        edges.append(Edge(
            from_currency="USD", to_currency=r["quote"], via=name, fee_pct=0.0, estimated_minutes=0,
            instructions=f"{name} official rate of {r.get('date', '')[:10]}, reference only (via Frankfurter)",
            exchange_rate=float(rate)))
    return edges


def mercado_edges_from(rows: list[dict]) -> list[Edge]:
    edges = []
    for t in rows:
        try:
            base, quote = t["pair"].split("-")
            bid, ask = float(t["buy"]), float(t["sell"])
        except (KeyError, ValueError):
            continue
        if bid <= 0 or ask <= 0:
            continue
        total = round(MERCADO_FEE_PCT + (ask - bid) / ask * 100, 3)
        edges.append(Edge(base, quote, "Mercado Bitcoin (BR)", total, 15,
                          f"Sell {base} for {quote} on Mercado Bitcoin, withdraw by PIX", exchange_rate=bid))
        edges.append(Edge(quote, base, "Mercado Bitcoin (BR)", total, 15,
                          f"Buy {base} with {quote} on Mercado Bitcoin, deposit by PIX", exchange_rate=1.0 / ask))
    return edges


def boc_edges_from(data: dict) -> list[Edge]:
    obs = data.get("observations") or []
    if not obs:
        return []
    last = obs[-1]
    rate = float(last["FXUSDCAD"]["v"])
    return [Edge("USD", "CAD", "Bank of Canada (CA)", 0.0, 0,
                 f"Bank of Canada daily average rate of {last['d']}, reference only. Source: Bank of Canada",
                 exchange_rate=rate)]


def _spread_pct(bid: float, ask: float) -> float:
    return round((ask - bid) / ask * 100, 3)


def criptoya_edges_from(rows: dict, fiat: str) -> list[Edge]:
    """Best sell and best buy of USDT for ``fiat`` across the exchanges CriptoYa lists.

    totalBid / totalAsk already include each exchange's fee, so fee_pct is 0. Quotes far from the
    median are dropped. One edge each way, from the exchange that gives the receiver the most."""
    bids, asks = {}, {}
    for name, q in (rows or {}).items():
        if not isinstance(q, dict):
            continue
        try:
            b, a = float(q["totalBid"]), float(q["totalAsk"])
        except (KeyError, TypeError, ValueError):
            continue
        if b > 0 and a > 0:
            bids[name], asks[name] = b, a
    if len(bids) < 2:
        return []

    def clean(d):
        vals = sorted(d.values())
        med = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
        return {k: v for k, v in d.items() if abs(v - med) / med * 100 <= CRIPTOYA_OUTLIER_PCT}
    bids, asks = clean(bids), clean(asks)
    edges = []
    if bids:
        n = max(bids, key=bids.get)
        edges.append(Edge("USDT", fiat, f"CriptoYa {n} ({fiat})", 0.0, 15,
                          f"Sell USDT for {fiat} on {n}, price from CriptoYa with fees included", exchange_rate=bids[n],
                          max_amount=float(CRIPTOYA_MAX_USDT)))
    if asks:
        n = min(asks, key=asks.get)
        edges.append(Edge(fiat, "USDT", f"CriptoYa {n} ({fiat})", 0.0, 15,
                          f"Buy USDT with {fiat} on {n}, price from CriptoYa with fees included", exchange_rate=1.0 / asks[n],
                          max_amount=round(CRIPTOYA_MAX_USDT * asks[n], 2)))
    return edges


def foxbit_edges_from(data: dict) -> list[Edge]:
    edges = []
    for m in (data or {}).get("data", []):
        pair = FOXBIT_MARKETS.get(m.get("market_symbol"))
        if not pair:
            continue
        try:
            bid = float(m["best"]["bid"]["price"])
            ask = float(m["best"]["ask"]["price"])
        except (KeyError, TypeError, ValueError):
            continue
        if bid <= 0 or ask <= 0:
            continue
        base, quote = pair
        fee = round(FOXBIT_TAKER_PCT + _spread_pct(bid, ask), 3)
        edges.append(Edge(base, quote, "Foxbit (BR)", fee, 15,
                          f"Sell {base} for {quote} on Foxbit, withdraw by PIX", exchange_rate=bid))
        edges.append(Edge(quote, base, "Foxbit (BR)", fee, 15,
                          f"Buy {base} with {quote} on Foxbit, deposit by PIX", exchange_rate=1.0 / ask))
    return edges


def coinsph_edges_from(rows: list[dict] | dict) -> list[Edge]:
    if isinstance(rows, dict):
        rows = [rows]
    edges = []
    for t in rows or []:
        pair = COINSPH_SYMBOLS.get(t.get("symbol"))
        if not pair:
            continue
        try:
            bid, ask = float(t["bidPrice"]), float(t["askPrice"])
        except (KeyError, TypeError, ValueError):
            continue
        if bid <= 0 or ask <= 0:
            continue
        base, quote = pair
        fee = _spread_pct(bid, ask)
        edges.append(Edge(base, quote, "Coins.ph (PH)", fee, 15,
                          f"Sell {base} for {quote} on Coins.ph (spread only, fee tier not added)", exchange_rate=bid))
        edges.append(Edge(quote, base, "Coins.ph (PH)", fee, 15,
                          f"Buy {base} with {quote} on Coins.ph (spread only, fee tier not added)", exchange_rate=1.0 / ask))
    return edges


def bitso_extra_edges_from(data: dict) -> list[Edge]:
    """Stablecoin and USD books against MXN, ARS, COP, BRL. Not the BTC/ETH books the ccxt adapter reads."""
    edges = []
    for t in (data or {}).get("payload", []):
        book = str(t.get("book", ""))
        base, _, quote = book.partition("_")
        if base not in BITSO_BASES or quote not in BITSO_QUOTES:
            continue
        try:
            bid, ask = float(t["bid"]), float(t["ask"])
        except (KeyError, TypeError, ValueError):
            continue
        if bid <= 0 or ask <= 0:
            continue
        b, q = base.upper(), quote.upper()
        fee = round(BITSO_TAKER_PCT.get(q, BITSO_TAKER_DEFAULT) + _spread_pct(bid, ask), 3)
        edges.append(Edge(b, q, "Bitso (extra books)", fee, 15,
                          f"Sell {b} for {q} on Bitso", exchange_rate=bid))
        edges.append(Edge(q, b, "Bitso (extra books)", fee, 15,
                          f"Buy {b} with {q} on Bitso", exchange_rate=1.0 / ask))
    return edges


def okx_p2p_edges_from(sell_book: dict, buy_book: dict, fiat: str) -> list[Edge]:
    """USDT <-> ``fiat`` from OKX's public P2P books.

    ``sell_book`` (side=sell) lists ads that SELL USDT: the user pays fiat, so FIAT -> USDT at 1/price.
    ``buy_book`` (side=buy) lists ads that BUY USDT: the user sells USDT, so USDT -> FIAT at price.
    The rate is the median of the best five ads (ads come best first). No P2P fee for takers; the ad
    price is what the counterparty asks, so the instructions say to check the ad before paying."""
    def prices(book: dict, key: str) -> list[float]:
        out = []
        for ad in ((book or {}).get("data") or {}).get(key) or []:
            try:
                p = float(ad["price"])
            except (KeyError, TypeError, ValueError):
                continue
            if p > 0:
                out.append(p)
        out = out[:OKX_P2P_TOP]
        if not out:
            return out
        vals = sorted(out)
        mid = len(vals) // 2
        return [vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2]

    edges = []
    (ask,) = prices(sell_book, "sell") or (0.0,)
    (bid,) = prices(buy_book, "buy") or (0.0,)
    if ask:
        edges.append(Edge(fiat, "USDT", "OKX P2P (live)", 0.0, 30,
                          f"Buy USDT with {fiat} on OKX P2P; check the ad price before you pay", exchange_rate=1.0 / ask))
    if bid:
        edges.append(Edge("USDT", fiat, "OKX P2P (live)", 0.0, 30,
                          f"Sell USDT for {fiat} on OKX P2P; check the ad price before you release", exchange_rate=bid))
    return edges


async def _get(client: httpx.AsyncClient, url: str, params: dict | None = None):
    resp = await client.get(url, params=params)
    resp.raise_for_status()
    return resp.json()


async def _cached(key: str, ttl: int, build) -> list[Edge]:
    now = time.monotonic()
    c = _cache[key]
    if c["edges"] and now - c["ts"] < ttl:
        return c["edges"]
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            edges = await build(client)
        if edges:
            c["edges"], c["ts"] = edges, now
        return edges or c["edges"]
    except Exception as e:
        logger.warning(f"{key} adapter failed: {e}")
        return c["edges"]


async def get_frankfurter_central_bank_edges() -> list[Edge]:
    if not enabled():
        return []

    async def build(client):
        edges = []
        for provider, quotes in (("BANXICO", "MXN"), ("BANREP", "COP"), ("BCCH", "CLP"),
                                 ("BCP", "PYG"), ("BCU", "UYU"), ("BCCR", "CRC")):
            rows = await _get(client, FRANKFURTER_URL, {"base": "USD", "quotes": quotes, "providers": provider})
            edges += frankfurter_edges_from(rows, provider)
        return edges
    return await _cached("frankfurter", TTL, build)


async def get_mercado_bitcoin_edges() -> list[Edge]:
    if not enabled():
        return []

    async def build(client):
        rows = await _get(client, MERCADO_URL, {"symbols": "USDC-BRL,USDT-BRL,BTC-BRL"})
        return mercado_edges_from(rows)
    return await _cached("mercado", MERCADO_TTL, build)


async def get_bank_of_canada_edges() -> list[Edge]:
    if not enabled():
        return []

    async def build(client):
        return boc_edges_from(await _get(client, BOC_URL, {"recent": 1}))
    return await _cached("boc", TTL, build)


async def get_criptoya_regional_edges() -> list[Edge]:
    if not enabled():
        return []

    async def build(client):
        edges = []
        for fiat in CRIPTOYA_FIATS:
            try:
                rows = await _get(client, CRIPTOYA_URL.format(fiat=fiat.lower()))
            except Exception as e:  # one corridor down must not hide the others
                logger.warning(f"criptoya {fiat} failed: {e}")
                continue
            edges += criptoya_edges_from(rows, fiat)
        return edges
    return await _cached("criptoya", MERCADO_TTL, build)


async def get_foxbit_edges() -> list[Edge]:
    if not enabled():
        return []

    async def build(client):
        return foxbit_edges_from(await _get(client, FOXBIT_URL))
    return await _cached("foxbit", MERCADO_TTL, build)


async def get_coinsph_edges() -> list[Edge]:
    if not enabled():
        return []

    async def build(client):
        edges = []
        for sym in COINSPH_SYMBOLS:
            edges += coinsph_edges_from(await _get(client, COINSPH_URL, {"symbol": sym}))
        return edges
    return await _cached("coinsph", MERCADO_TTL, build)


async def get_bitso_extra_edges() -> list[Edge]:
    if not enabled():
        return []

    async def build(client):
        return bitso_extra_edges_from(await _get(client, BITSO_URL))
    return await _cached("bitso", MERCADO_TTL, build)


async def get_okx_p2p_edges() -> list[Edge]:
    if not enabled():
        return []

    async def build(client):
        edges = []
        for fiat in OKX_P2P_FIATS:
            try:
                books = {}
                for side in ("sell", "buy"):
                    books[side] = await _get(client, OKX_P2P_URL, {
                        "t": int(time.time() * 1000), "quoteCurrency": fiat, "baseCurrency": "USDT", "side": side})
            except Exception as e:  # one corridor down must not hide the other
                logger.warning(f"okx p2p {fiat} failed: {e}")
                continue
            edges += okx_p2p_edges_from(books["sell"], books["buy"], fiat)
        return edges
    return await _cached("okx_p2p", MERCADO_TTL, build)
