"""
Direct API adapters — live rates from exchanges without CCXT support.
Bitso (LatAm), Buda (Chile/Colombia/Peru), CoinGecko (emerging market reference),
Yadio (LatAm P2P), VALR (South Africa),
CoinDCX/WazirX (India), SatoshiTango (Argentina), FloatRates (FX fallback).
"""

import asyncio
import logging
import os
import ssl
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import certifi
import httpx

from coinnect.routing.engine import Edge
from coinnect.routing.venue_terms import (
    BITSO_TAKER_DEFAULT, BITSO_TAKER_PCT, BUDA_STABLE_PCT, BUDA_TAKER_PCT, CRIPTOYA_MAX_USDT, CRIPTOYA_QUOTED_USDT,
    VALR_TAKER_PCT,
)

logger = logging.getLogger(__name__)

# ── TTL caches ───────────────────────────────────────────────────────────────

_bitso_cache: dict = {"edges": [], "ts": 0.0}
_buda_cache: dict = {"edges": [], "ts": 0.0}
_coingecko_cache: dict = {"edges": [], "ts": 0.0}
_frankfurter_cache: dict = {"edges": [], "ts": 0.0}
_currencyapi_cache: dict = {"edges": [], "ts": 0.0}
_bluelytics_cache: dict = {"edges": [], "ts": 0.0}
_criptoya_cache: dict = {"edges": [], "ts": 0.0}
_criptoya_pairs_cache: dict = {"edges": [], "ts": 0.0}
_bcb_cache: dict = {"edges": [], "ts": 0.0}
_banxico_cache: dict = {"edges": [], "ts": 0.0}
_trm_cache: dict = {"edges": [], "ts": 0.0}
_yadio_cache: dict = {"edges": [], "ts": 0.0}
_ambito_cache: dict = {"edges": [], "ts": 0.0}
_tgju_cache: dict = {"edges": [], "ts": 0.0}
_valr_cache: dict = {"edges": [], "ts": 0.0}
_coindcx_cache: dict = {"edges": [], "ts": 0.0}
_wazirx_cache: dict = {"edges": [], "ts": 0.0}
_satoshitango_cache: dict = {"edges": [], "ts": 0.0}
_floatrates_cache: dict = {"edges": [], "ts": 0.0}
_binance_p2p_cache: dict = {"edges": [], "ts": 0.0}
_tcmb_cache: dict = {"edges": [], "ts": 0.0}
_nrb_cache: dict = {"edges": [], "ts": 0.0}
_nbp_cache: dict = {"edges": [], "ts": 0.0}
_cnb_cache: dict = {"edges": [], "ts": 0.0}
_nbu_cache: dict = {"edges": [], "ts": 0.0}
_nbg_cache: dict = {"edges": [], "ts": 0.0}
_boi_cache: dict = {"edges": [], "ts": 0.0}
_bnr_cache: dict = {"edges": [], "ts": 0.0}
_cbr_cache: dict = {"edges": [], "ts": 0.0}
_uphold_cache: dict = {"edges": [], "ts": 0.0}
_coinbase_cache: dict = {"edges": [], "ts": 0.0}
_gemini_cache: dict = {"edges": [], "ts": 0.0}
_bithumb_cache: dict = {"edges": [], "ts": 0.0}
_bitflyer_cache: dict = {"edges": [], "ts": 0.0}
_independentreserve_cache: dict = {"edges": [], "ts": 0.0}
_coinpaprika_cache: dict = {"edges": [], "ts": 0.0}
_coinlore_cache: dict = {"edges": [], "ts": 0.0}

BITSO_TTL = 180       # 3 minutes
BUDA_TTL = 180        # 3 minutes
COINGECKO_TTL = 300   # 5 minutes
FRANKFURTER_TTL = 1800  # 30 minutes (ECB updates daily)
CURRENCYAPI_TTL = 1800  # 30 minutes
BLUELYTICS_TTL = 900    # 15 minutes
CRIPTOYA_TTL = 300      # 5 minutes
BCB_TTL = 3600          # 60 minutes (updates once daily)
BANXICO_TTL = 3600      # 60 minutes (updates once daily)
TRM_TTL = 3600          # 60 minutes
YADIO_TTL = 300         # 5 minutes
AMBITO_TTL = 900        # 15 minutes
TGJU_TTL = 900          # 15 minutes
VALR_TTL = 180          # 3 minutes
COINDCX_TTL = 180       # 3 minutes
WAZIRX_TTL = 180        # 3 minutes
SATOSHITANGO_TTL = 300  # 5 minutes
FLOATRATES_TTL = 3600   # 60 minutes (daily data)
BINANCE_P2P_TTL = 300   # 5 minutes
TCMB_TTL = 3600         # 60 minutes (updates once daily)
NRB_TTL = 3600          # 60 minutes (updates once daily)
NBP_TTL = 3600          # 60 minutes (updates once daily)
CNB_TTL = 3600          # 60 minutes (updates once daily)
NBU_TTL = 3600          # 60 minutes (updates once daily)
NBG_TTL = 3600          # 60 minutes (updates once daily)
BOI_TTL = 3600          # 60 minutes (updates once daily)
BNR_TTL = 3600          # 60 minutes (updates once daily)
CBR_TTL = 3600          # 60 minutes (updates once daily)
UPHOLD_TTL = 300        # 5 minutes
COINBASE_TTL = 180      # 3 minutes
GEMINI_TTL = 180        # 3 minutes
BITHUMB_TTL = 180       # 3 minutes
BITFLYER_TTL = 180      # 3 minutes
INDEPENDENTRESERVE_TTL = 180  # 3 minutes
COINPAPRIKA_TTL = 300         # 5 minutes (free tier ~10k calls/month)
COINLORE_TTL = 300             # 5 minutes

HEADERS = {"User-Agent": "Coinnect/1.0 (coinnect.bot)"}


# ── Bitso ────────────────────────────────────────────────────────────────────

BITSO_BOOKS = {
    "btc_mxn", "eth_mxn", "usdc_mxn", "usdt_mxn",
    "btc_ars", "usdt_ars",
    "btc_brl", "usdt_brl",
    "btc_cop",
}


async def get_bitso_edges() -> list[Edge]:
    """Fetch live rates from Bitso public ticker API."""
    now = time.monotonic()
    if _bitso_cache["edges"] and (now - _bitso_cache["ts"]) < BITSO_TTL:
        return _bitso_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://api.bitso.com/v3/ticker/")
            resp.raise_for_status()
            data = resp.json()

        for ticker in data.get("payload", []):
            book = ticker.get("book", "")
            if book not in BITSO_BOOKS:
                continue
            last = float(ticker.get("last", 0))
            if not last:
                continue

            base, quote = book.split("_")
            base = base.upper()
            quote = quote.upper()

            edges.append(Edge(
                from_currency=base,
                to_currency=quote,
                via="Bitso",
                fee_pct=BITSO_TAKER_PCT.get(quote, BITSO_TAKER_DEFAULT),
                estimated_minutes=15,
                instructions=f"Sell {base} for {quote} on Bitso",
                exchange_rate=last,
            ))
            edges.append(Edge(
                from_currency=quote,
                to_currency=base,
                via="Bitso",
                fee_pct=BITSO_TAKER_PCT.get(quote, BITSO_TAKER_DEFAULT),
                estimated_minutes=15,
                instructions=f"Buy {base} with {quote} on Bitso",
                exchange_rate=1.0 / last,
            ))

        _bitso_cache["edges"] = edges
        _bitso_cache["ts"] = now
        logger.info(f"Bitso: loaded {len(edges)} edges from {len(BITSO_BOOKS)} books")
    except Exception as e:
        logger.warning(f"Bitso adapter failed: {e}")
        return _bitso_cache["edges"]  # stale cache on error

    return edges


# ── Buda ─────────────────────────────────────────────────────────────────────

BUDA_MARKETS = [
    "btc-clp", "eth-clp", "usdc-clp",
    "btc-cop", "usdc-cop",
    "btc-pen", "usdc-pen",
]


async def get_buda_edges() -> list[Edge]:
    """Fetch live rates from Buda.com public ticker API."""
    now = time.monotonic()
    if _buda_cache["edges"] and (now - _buda_cache["ts"]) < BUDA_TTL:
        return _buda_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            for market_id in BUDA_MARKETS:
                try:
                    url = f"https://www.buda.com/api/v2/markets/{market_id}/ticker"
                    resp = await client.get(url)
                    resp.raise_for_status()
                    ticker = resp.json().get("ticker", {})

                    last_price_raw = ticker.get("last_price", [])
                    if isinstance(last_price_raw, list) and len(last_price_raw) >= 1:
                        last = float(last_price_raw[0])
                    elif isinstance(last_price_raw, (int, float, str)):
                        last = float(last_price_raw)
                    else:
                        continue

                    if not last:
                        continue

                    base, quote = market_id.split("-")
                    base = base.upper()
                    quote = quote.upper()

                    edges.append(Edge(
                        from_currency=base,
                        to_currency=quote,
                        via="Buda",
                        fee_pct=BUDA_STABLE_PCT if base in ("USDC", "USDT") else BUDA_TAKER_PCT,
                        estimated_minutes=20,
                        instructions=f"Sell {base} for {quote} on Buda.com",
                        exchange_rate=last,
                    ))
                    edges.append(Edge(
                        from_currency=quote,
                        to_currency=base,
                        via="Buda",
                        fee_pct=BUDA_STABLE_PCT if base in ("USDC", "USDT") else BUDA_TAKER_PCT,
                        estimated_minutes=20,
                        instructions=f"Buy {base} with {quote} on Buda.com",
                        exchange_rate=1.0 / last,
                    ))
                except Exception as e:
                    logger.warning(f"Buda market {market_id} failed: {e}")

        _buda_cache["edges"] = edges
        _buda_cache["ts"] = now
        logger.info(f"Buda: loaded {len(edges)} edges from {len(BUDA_MARKETS)} markets")
    except Exception as e:
        logger.warning(f"Buda adapter failed: {e}")
        return _buda_cache["edges"]

    return edges


# ── CoinGecko ────────────────────────────────────────────────────────────────

COINGECKO_IDS = "bitcoin,ethereum,usd-coin,tether"
COINGECKO_VS = "ngn,kes,ghs,tzs,ugx,zar,php,inr,bdt,pkr,idr,vnd,thb,aed,sar,try,uah,xof,xaf"

# Map CoinGecko coin ids → standard ticker symbols
CG_SYMBOL_MAP = {
    "bitcoin": "BTC",
    "ethereum": "ETH",
    "usd-coin": "USDC",
    "tether": "USDT",
}


async def get_coingecko_edges() -> list[Edge]:
    """Fetch crypto→fiat reference rates from CoinGecko (single batched request)."""
    now = time.monotonic()
    if _coingecko_cache["edges"] and (now - _coingecko_cache["ts"]) < COINGECKO_TTL:
        return _coingecko_cache["edges"]

    edges: list[Edge] = []
    try:
        url = (
            "https://api.coingecko.com/api/v3/simple/price"
            f"?ids={COINGECKO_IDS}&vs_currencies={COINGECKO_VS}"
        )
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()

        for coin_id, prices in data.items():
            crypto = CG_SYMBOL_MAP.get(coin_id)
            if not crypto:
                continue
            for fiat_lower, price in prices.items():
                if not price:
                    continue
                fiat = fiat_lower.upper()
                rate = float(price)

                edges.append(Edge(
                    from_currency=crypto,
                    to_currency=fiat,
                    via="CoinGecko (market)",
                    fee_pct=0.0,
                    estimated_minutes=0,
                    instructions="Reference market rate — not a direct transfer provider",
                    exchange_rate=rate,
                ))
                edges.append(Edge(
                    from_currency=fiat,
                    to_currency=crypto,
                    via="CoinGecko (market)",
                    fee_pct=0.0,
                    estimated_minutes=0,
                    instructions="Reference market rate — not a direct transfer provider",
                    exchange_rate=1.0 / rate,
                ))

        _coingecko_cache["edges"] = edges
        _coingecko_cache["ts"] = now
        logger.info(f"CoinGecko: loaded {len(edges)} reference edges")
    except Exception as e:
        logger.warning(f"CoinGecko adapter failed: {e}")
        return _coingecko_cache["edges"]

    return edges


# ── Frankfurter (ECB reference rates) ──────────────────────────────────────


async def get_frankfurter_edges() -> list[Edge]:
    """Fetch FX reference rates from Frankfurter (ECB data), USD and EUR bases."""
    now = time.monotonic()
    if _frankfurter_cache["edges"] and (now - _frankfurter_cache["ts"]) < FRANKFURTER_TTL:
        return _frankfurter_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            # Fetch USD-based rates
            resp_usd = await client.get("https://api.frankfurter.dev/v1/latest?from=USD")
            resp_usd.raise_for_status()
            usd_data = resp_usd.json()

            for currency, rate in usd_data.get("rates", {}).items():
                if not rate:
                    continue
                edges.append(Edge(
                    from_currency="USD",
                    to_currency=currency.upper(),
                    via="Market rate",
                    fee_pct=0.5,
                    estimated_minutes=0,
                    instructions="Market rate conversion — verify actual cost with your bank or exchange (~est. 0.5% typical spread)",
                    exchange_rate=float(rate),
                ))

            # Fetch EUR-based rates
            resp_eur = await client.get("https://api.frankfurter.dev/v1/latest?from=EUR")
            resp_eur.raise_for_status()
            eur_data = resp_eur.json()

            for currency, rate in eur_data.get("rates", {}).items():
                if not rate:
                    continue
                edges.append(Edge(
                    from_currency="EUR",
                    to_currency=currency.upper(),
                    via="Market rate",
                    fee_pct=0.5,
                    estimated_minutes=0,
                    instructions="Market rate conversion — verify actual cost with your bank or exchange (~est. 0.5% typical spread)",
                    exchange_rate=float(rate),
                ))

        _frankfurter_cache["edges"] = edges
        _frankfurter_cache["ts"] = now
        logger.info(f"Frankfurter: loaded {len(edges)} ECB reference edges")
    except Exception as e:
        logger.warning(f"Frankfurter adapter failed: {e}")
        return _frankfurter_cache["edges"]

    return edges


# ── Currency API (fawazahmed0 CDN fallback) ────────────────────────────────


async def get_currencyapi_edges() -> list[Edge]:
    """Fetch 150+ currency rates from fawazahmed0 CDN (fallback for exotic currencies)."""
    now = time.monotonic()
    if _currencyapi_cache["edges"] and (now - _currencyapi_cache["ts"]) < CURRENCYAPI_TTL:
        return _currencyapi_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            # Fetch USD-based rates
            resp = await client.get(
                "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json"
            )
            resp.raise_for_status()
            data = resp.json()

            rates = data.get("usd", {})
            for currency, rate in rates.items():
                if not rate or currency == "usd":
                    continue
                edges.append(Edge(
                    from_currency="USD",
                    to_currency=currency.upper(),
                    via="Market rate",
                    fee_pct=0.5,
                    estimated_minutes=0,
                    instructions="Market rate conversion — verify actual cost with your bank or exchange (~est. 0.5% typical spread)",
                    exchange_rate=float(rate),
                ))

            # Fetch EUR-based rates for broader corridor coverage
            resp_eur = await client.get(
                "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/eur.json"
            )
            resp_eur.raise_for_status()
            eur_data = resp_eur.json()

            eur_rates = eur_data.get("eur", {})
            for currency, rate in eur_rates.items():
                if not rate or currency == "eur":
                    continue
                edges.append(Edge(
                    from_currency="EUR",
                    to_currency=currency.upper(),
                    via="Market rate",
                    fee_pct=0.5,
                    estimated_minutes=0,
                    instructions="Market rate conversion — verify actual cost with your bank or exchange (~est. 0.5% typical spread)",
                    exchange_rate=float(rate),
                ))

        _currencyapi_cache["edges"] = edges
        _currencyapi_cache["ts"] = now
        logger.info(f"CurrencyAPI: loaded {len(edges)} reference edges")
    except Exception as e:
        logger.warning(f"CurrencyAPI adapter failed: {e}")
        return _currencyapi_cache["edges"]

    return edges


# ── Bluelytics (Argentina parallel rates) ─────────────────────────────────


async def get_bluelytics_edges() -> list[Edge]:
    """Fetch Argentine blue/official dollar and euro rates from Bluelytics."""
    now = time.monotonic()
    if _bluelytics_cache["edges"] and (now - _bluelytics_cache["ts"]) < BLUELYTICS_TTL:
        return _bluelytics_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://api.bluelytics.com.ar/v2/latest")
            resp.raise_for_status()
            data = resp.json()

        blue = data.get("blue", {})
        oficial = data.get("oficial", {})
        blue_euro = data.get("blue_euro", {})

        blue_avg = blue.get("value_avg")
        if blue_avg:
            edges.append(Edge(
                from_currency="USD",
                to_currency="ARS",
                via="Blue market (AR)",
                fee_pct=0.0,
                estimated_minutes=0,
                instructions="Argentine parallel market rate — reference only",
                exchange_rate=float(blue_avg),
            ))

        oficial_avg = oficial.get("value_avg")
        if oficial_avg:
            edges.append(Edge(
                from_currency="USD",
                to_currency="ARS",
                via="Official (AR)",
                fee_pct=0.0,
                estimated_minutes=0,
                instructions="Argentine parallel market rate — reference only",
                exchange_rate=float(oficial_avg),
            ))

        blue_euro_avg = blue_euro.get("value_avg")
        if blue_euro_avg:
            edges.append(Edge(
                from_currency="EUR",
                to_currency="ARS",
                via="Blue market (AR)",
                fee_pct=0.0,
                estimated_minutes=0,
                instructions="Argentine parallel market rate — reference only",
                exchange_rate=float(blue_euro_avg),
            ))

        _bluelytics_cache["edges"] = edges
        _bluelytics_cache["ts"] = now
        logger.info(f"Bluelytics: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"Bluelytics adapter failed: {e}")
        return _bluelytics_cache["edges"]

    return edges


# ── Ámbito (Argentina dólar informal, second source next to Bluelytics) ───


def _parse_ambito_informal(data: dict) -> list[Edge]:
    """Parse mercados.ambito.com/dolar/informal/variacion (AR decimal commas)."""
    def _num(v) -> float:
        return float(str(v).replace(".", "").replace(",", "."))

    compra, venta = _num(data["compra"]), _num(data["venta"])
    if compra <= 0 or venta <= 0:
        return []
    return [Edge(
        from_currency="USD",
        to_currency="ARS",
        via="Ambito informal (AR)",
        fee_pct=0.0,
        estimated_minutes=0,
        instructions="Argentine parallel market rate (Ambito, mid of buy/sell) — reference only",
        exchange_rate=(compra + venta) / 2,
    )]


async def get_ambito_edges() -> list[Edge]:
    """Fetch the Argentine informal (blue) dollar from Ámbito."""
    now = time.monotonic()
    if _ambito_cache["edges"] and (now - _ambito_cache["ts"]) < AMBITO_TTL:
        return _ambito_cache["edges"]
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://mercados.ambito.com/dolar/informal/variacion")
            resp.raise_for_status()
            edges = _parse_ambito_informal(resp.json())
        _ambito_cache["edges"] = edges
        _ambito_cache["ts"] = now
        logger.info(f"Ambito: loaded {len(edges)} edges")
        return edges
    except Exception as e:
        logger.warning(f"Ambito adapter failed: {e}")
        return _ambito_cache["edges"]


# ── TGJU (Iran open-market USD/IRR) ────────────────────────────────────────


def _parse_tgju_usd_irr(data: dict) -> list[Edge]:
    """Parse call1.tgju.org/ajax.json; price_dollar_rl is IRR per 1 USD."""
    p = data["current"]["price_dollar_rl"]["p"]
    rate = float(str(p).replace(",", ""))
    if rate <= 0:
        return []
    return [Edge(
        from_currency="USD",
        to_currency="IRR",
        via="Open market (IR, TGJU)",
        fee_pct=0.0,
        estimated_minutes=0,
        instructions="Iran free/open-market USD rate (TGJU) — reference only",
        exchange_rate=rate,
    )]


async def get_tgju_edges() -> list[Edge]:
    """Fetch Iran open-market USD/IRR from TGJU."""
    now = time.monotonic()
    if _tgju_cache["edges"] and (now - _tgju_cache["ts"]) < TGJU_TTL:
        return _tgju_cache["edges"]
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://call1.tgju.org/ajax.json")
            resp.raise_for_status()
            edges = _parse_tgju_usd_irr(resp.json())
        _tgju_cache["edges"] = edges
        _tgju_cache["ts"] = now
        logger.info(f"TGJU: loaded {len(edges)} edges")
        return edges
    except Exception as e:
        logger.warning(f"TGJU adapter failed: {e}")
        return _tgju_cache["edges"]


# ── CriptoYa (Argentina crypto exchange rates) ────────────────────────────


async def get_criptoya_edges() -> list[Edge]:
    """Fetch USDT/ARS rates from Argentine crypto exchanges via CriptoYa."""
    now = time.monotonic()
    if _criptoya_cache["edges"] and (now - _criptoya_cache["ts"]) < CRIPTOYA_TTL:
        return _criptoya_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://criptoya.com/api/usdt/ars")
            resp.raise_for_status()
            data = resp.json()

        for exchange, info in data.items():
            if not isinstance(info, dict):
                continue
            bid = info.get("bid")
            if not bid:
                continue

            edges.append(Edge(
                from_currency="USDT",
                to_currency="ARS",
                via=f"{exchange} (AR)",
                fee_pct=0.5,
                estimated_minutes=5,
                instructions=f"Sell USDT for ARS on {exchange}",
                exchange_rate=float(bid),
            ))

        _criptoya_cache["edges"] = edges
        _criptoya_cache["ts"] = now
        logger.info(f"CriptoYa: loaded {len(edges)} edges from {len(data)} exchanges")
    except Exception as e:
        logger.warning(f"CriptoYa adapter failed: {e}")
        return _criptoya_cache["edges"]

    return edges


# ── CriptoYa extra pairs (MXN, BRL, COP, PEN) ──────────────────────────────

CRIPTOYA_PAIR_FIATS = ("MXN", "BRL", "COP", "PEN")
CRIPTOYA_PAIR_AMOUNT = CRIPTOYA_QUOTED_USDT
CRIPTOYA_OUTLIER_PCT = 5.0  # drop quotes this far from the pair's median


def _criptoya_pair_edges(fiat: str, data: dict) -> list[Edge]:
    """Turn one CriptoYa /api/usdt/<fiat>/<amount> payload into edges.

    totalAsk = fiat paid per USDT bought (fees included); totalBid = fiat
    received per USDT sold. One edge per exchange per direction. Zero or
    wildly off quotes (stale P2P books) are dropped per direction.
    """
    from statistics import median

    def _num(info: dict, key: str) -> float | None:
        try:
            v = float(info.get(key) or 0)
        except (TypeError, ValueError):
            return None
        return v if v > 0 else None

    rows = {
        name: (_num(info, "totalAsk"), _num(info, "totalBid"))
        for name, info in data.items() if isinstance(info, dict)
    }

    def _sane(idx: int) -> dict[str, float]:
        vals = {n: r[idx] for n, r in rows.items() if r[idx]}
        if not vals:
            return {}
        med = median(vals.values())
        return {
            n: v for n, v in vals.items()
            if abs(v - med) / med * 100 <= CRIPTOYA_OUTLIER_PCT
        }

    asks, bids = _sane(0), _sane(1)
    edges: list[Edge] = []
    for name in rows:
        via = f"{name} (CriptoYa)"
        if name in bids:
            edges.append(Edge(
                from_currency="USDT", to_currency=fiat, via=via,
                fee_pct=0.0, estimated_minutes=10,
                instructions=f"Sell USDT for {fiat} on {name} (rate via CriptoYa)",
                exchange_rate=bids[name],
                max_amount=float(CRIPTOYA_MAX_USDT),
            ))
        if name in asks:
            edges.append(Edge(
                from_currency=fiat, to_currency="USDT", via=via,
                fee_pct=0.0, estimated_minutes=10,
                instructions=f"Buy USDT with {fiat} on {name} (rate via CriptoYa)",
                exchange_rate=1.0 / asks[name],
                max_amount=round(CRIPTOYA_MAX_USDT * asks[name], 2),
            ))
    return edges


async def get_criptoya_pairs_edges() -> list[Edge]:
    """USDT<->MXN/BRL/COP/PEN from LatAm exchanges via CriptoYa (cache 5 min)."""
    now = time.monotonic()
    if _criptoya_pairs_cache["edges"] and (now - _criptoya_pairs_cache["ts"]) < CRIPTOYA_TTL:
        return _criptoya_pairs_cache["edges"]

    edges: list[Edge] = []
    ok = 0
    async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
        for fiat in CRIPTOYA_PAIR_FIATS:
            try:
                resp = await client.get(
                    f"https://criptoya.com/api/usdt/{fiat.lower()}/{CRIPTOYA_PAIR_AMOUNT}"
                )
                resp.raise_for_status()
                edges.extend(_criptoya_pair_edges(fiat, resp.json()))
                ok += 1
            except Exception as e:
                logger.warning(f"CriptoYa pairs {fiat} failed: {e}")

    if not ok:
        return _criptoya_pairs_cache["edges"]
    _criptoya_pairs_cache["edges"] = edges
    _criptoya_pairs_cache["ts"] = now
    logger.info(f"CriptoYa pairs: loaded {len(edges)} edges ({ok}/{len(CRIPTOYA_PAIR_FIATS)} fiats)")
    return edges


# ── BCB PTAX (Brazil official rate) ────────────────────────────────────────


async def get_bcb_edges() -> list[Edge]:
    """Fetch the latest official USD/BRL PTAX rate from the Brazilian Central Bank.

    PTAX is published on business days only, after ~13:00 Brasília. Asking for
    "today" returned nothing on weekends, holidays and every morning, so ask
    for the last 10 days and keep the newest quote.
    """
    now = time.monotonic()
    if _bcb_cache["edges"] and (now - _bcb_cache["ts"]) < BCB_TTL:
        return _bcb_cache["edges"]

    edges: list[Edge] = []
    try:
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=10)
        url = (
            "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
            "CotacaoDolarPeriodo(dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)"
            f"?@dataInicial='{start:%m-%d-%Y}'&@dataFinalCotacao='{end:%m-%d-%Y}'&$format=json"
        )
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
        edges = _bcb_edges_from(data)
        if edges:
            _bcb_cache["edges"] = edges
            _bcb_cache["ts"] = now
        logger.info(f"BCB: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"BCB adapter failed: {e}")
        return _bcb_cache["edges"]

    return edges or _bcb_cache["edges"]


def _bcb_edges_from(data: dict) -> list[Edge]:
    values = [v for v in data.get("value", []) if v.get("cotacaoVenda")]
    if not values:
        return []
    last = max(values, key=lambda v: v.get("dataHoraCotacao", ""))
    return [Edge(
        from_currency="USD", to_currency="BRL", via="BCB PTAX (BR)", fee_pct=0.0,
        estimated_minutes=0,
        instructions=f"Brazilian Central Bank PTAX rate of {last.get('dataHoraCotacao', '')[:10]} — reference only",
        exchange_rate=float(last["cotacaoVenda"]),
    )]


# ── Banguat (Guatemala official reference rate) ────────────────────────────

_banguat_cache: dict = {"edges": [], "ts": 0.0}
BANGUAT_URL = "https://www.banguat.gob.gt/variables/ws/TipoCambio.asmx"
BANGUAT_SOAP = (
    '<?xml version="1.0" encoding="utf-8"?><soap:Envelope '
    'xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
    '<TipoCambioDia xmlns="http://www.banguat.gob.gt/variables/ws/" /></soap:Body></soap:Envelope>'
)


def _banguat_edges_from(xml_text: str) -> list[Edge]:
    import re as _re
    m = _re.search(r"<referencia>([0-9.]+)</referencia>", xml_text)
    if not m:
        return []
    d = _re.search(r"<fecha>([0-9/]+)</fecha>", xml_text)
    rate = float(m.group(1))
    if not 4 < rate < 15:  # GTQ per USD has sat near 7.6-7.9 for two decades
        return []
    return [Edge(
        from_currency="USD", to_currency="GTQ", via="Banguat (GT)", fee_pct=0.0,
        estimated_minutes=0,
        instructions=f"Banco de Guatemala reference rate of {d.group(1) if d else 'today'} — reference only",
        exchange_rate=rate,
    )]


async def get_banguat_edges() -> list[Edge]:
    """Official USD/GTQ reference rate (Banco de Guatemala public SOAP service, no key)."""
    now = time.monotonic()
    if _banguat_cache["edges"] and (now - _banguat_cache["ts"]) < BCB_TTL:
        return _banguat_cache["edges"]
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.post(BANGUAT_URL, content=BANGUAT_SOAP, headers={
                "Content-Type": "text/xml; charset=utf-8",
                "SOAPAction": '"http://www.banguat.gob.gt/variables/ws/TipoCambioDia"'})
            resp.raise_for_status()
        edges = _banguat_edges_from(resp.text)
        if edges:
            _banguat_cache.update(edges=edges, ts=now)
        return edges or _banguat_cache["edges"]
    except Exception as e:
        logger.warning(f"Banguat adapter failed: {e}")
        return _banguat_cache["edges"]


# ── BCRP (Peru official interbank rate) ────────────────────────────────────

_bcrp_cache: dict = {"edges": [], "ts": 0.0}


def _bcrp_edges_from(data: dict) -> list[Edge]:
    for period in reversed(data.get("periods", [])):
        try:
            rate = float(period["values"][0])
        except (KeyError, IndexError, TypeError, ValueError):  # "n.d." on holidays
            continue
        if not 2 < rate < 6:
            return []
        return [Edge(
            from_currency="USD", to_currency="PEN", via="BCRP (PE)", fee_pct=0.0,
            estimated_minutes=0,
            instructions=f"Banco Central de Reserva del Perú interbank rate of {period.get('name', '')} — reference only",
            exchange_rate=rate,
        )]
    return []


async def get_bcrp_edges() -> list[Edge]:
    """Official USD/PEN interbank sell rate (BCRP series PD04638PD, public API, no key)."""
    now = time.monotonic()
    if _bcrp_cache["edges"] and (now - _bcrp_cache["ts"]) < BCB_TTL:
        return _bcrp_cache["edges"]
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=12)
    url = ("https://estadisticas.bcrp.gob.pe/estadisticas/series/api/PD04638PD/json/"
           f"{start:%Y-%m-%d}/{end:%Y-%m-%d}")
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get(url)
            resp.raise_for_status()
        edges = _bcrp_edges_from(resp.json())
        if edges:
            _bcrp_cache.update(edges=edges, ts=now)
        return edges or _bcrp_cache["edges"]
    except Exception as e:
        logger.warning(f"BCRP adapter failed: {e}")
        return _bcrp_cache["edges"]


# ── Banxico (Mexico official rate) ─────────────────────────────────────────


async def get_banxico_edges() -> list[Edge]:
    """Fetch official USD/MXN FIX rate from Banco de México (SIE API).

    Requires BMX_TOKEN env var (free token from banxico.org.mx/SieAPIRest/).
    Series SF43718 = Tipo de cambio pesos por dólar E.U.A. (FIX).
    """
    now = time.monotonic()
    if _banxico_cache["edges"] and (now - _banxico_cache["ts"]) < BANXICO_TTL:
        return _banxico_cache["edges"]

    edges: list[Edge] = []
    token = os.environ.get("BMX_TOKEN", "")
    if not token:
        logger.warning("Banxico: BMX_TOKEN not set — skipping")
        return _banxico_cache["edges"]

    try:
        url = (
            "https://www.banxico.org.mx/SieAPIRest/service/v1/"
            "series/SF43718/datos/oportuno"
        )
        headers = {**HEADERS, "Bmx-Token": token, "Accept": "application/json"}
        async with httpx.AsyncClient(headers=headers, timeout=15) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()

        # Response shape:
        # {"bmx":{"series":[{"idSerie":"SF43718","titulo":"...","datos":[{"fecha":"dd/mm/yyyy","dato":"19.1234"}]}]}}
        series = data.get("bmx", {}).get("series", [])
        if series:
            datos = series[0].get("datos", [])
            if datos:
                dato = datos[-1].get("dato", "")
                # dato can be "N/E" on non-business days
                if dato and dato != "N/E":
                    rate = float(dato.replace(",", ""))
                    if rate > 0:
                        edges.append(Edge(
                            from_currency="USD",
                            to_currency="MXN",
                            via="Banxico (MX)",
                            fee_pct=0.0,
                            estimated_minutes=0,
                            instructions="Banco de México official FIX rate — reference only",
                            exchange_rate=rate,
                        ))

        _banxico_cache["edges"] = edges
        _banxico_cache["ts"] = now
        logger.info(f"Banxico: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"Banxico adapter failed: {e}")
        return _banxico_cache["edges"]

    return edges


# ── TRM (Colombia official rate) ───────────────────────────────────────────


async def get_trm_edges() -> list[Edge]:
    """Fetch official USD/COP TRM rate from Colombia's datos.gov.co."""
    now = time.monotonic()
    if _trm_cache["edges"] and (now - _trm_cache["ts"]) < TRM_TTL:
        return _trm_cache["edges"]

    edges: list[Edge] = []
    try:
        url = (
            "https://www.datos.gov.co/resource/32sa-8pi3.json"
            "?$order=vigenciadesde%20DESC&$limit=1"
        )
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()

        if data and isinstance(data, list):
            valor = data[0].get("valor")
            if valor:
                edges.append(Edge(
                    from_currency="USD",
                    to_currency="COP",
                    via="TRM (CO)",
                    fee_pct=0.0,
                    estimated_minutes=0,
                    instructions="Colombian official TRM rate — reference only",
                    exchange_rate=float(valor),
                ))

        _trm_cache["edges"] = edges
        _trm_cache["ts"] = now
        logger.info(f"TRM: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"TRM adapter failed: {e}")
        return _trm_cache["edges"]

    return edges


# ── Yadio (LatAm P2P rates) ─────────────────────────────────────────────


async def get_yadio_edges() -> list[Edge]:
    """Fetch P2P/parallel market rates from Yadio (126 currencies, LatAm specialty)."""
    now = time.monotonic()
    if _yadio_cache["edges"] and (now - _yadio_cache["ts"]) < YADIO_TTL:
        return _yadio_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            # Fetch USD-based rates
            resp_usd = await client.get("https://api.yadio.io/exrates/USD")
            resp_usd.raise_for_status()
            usd_data = resp_usd.json()

            usd_rates = usd_data.get("USD", {})
            for currency, rate in usd_rates.items():
                if not rate or currency == "USD":
                    continue
                edges.append(Edge(
                    from_currency="USD",
                    to_currency=currency.upper(),
                    via="Yadio (P2P)",
                    fee_pct=0.3,
                    estimated_minutes=0,
                    instructions="P2P market rate — verify actual cost with your local P2P provider (~est. 0.3% spread)",
                    exchange_rate=float(rate),
                ))

            # Fetch EUR-based rates
            resp_eur = await client.get("https://api.yadio.io/exrates/EUR")
            resp_eur.raise_for_status()
            eur_data = resp_eur.json()

            eur_rates = eur_data.get("EUR", {})
            for currency, rate in eur_rates.items():
                if not rate or currency == "EUR":
                    continue
                edges.append(Edge(
                    from_currency="EUR",
                    to_currency=currency.upper(),
                    via="Yadio (P2P)",
                    fee_pct=0.3,
                    estimated_minutes=0,
                    instructions="P2P market rate — verify actual cost with your local P2P provider (~est. 0.3% spread)",
                    exchange_rate=float(rate),
                ))

        _yadio_cache["edges"] = edges
        _yadio_cache["ts"] = now
        logger.info(f"Yadio: loaded {len(edges)} P2P reference edges")
    except Exception as e:
        logger.warning(f"Yadio adapter failed: {e}")
        return _yadio_cache["edges"]

    return edges


# ── VALR (South Africa) ─────────────────────────────────────────────────

VALR_ZAR_PAIRS = {"BTCZAR", "ETHZAR", "USDCZAR", "USDTZAR"}
VALR_FEE = VALR_TAKER_PCT


async def get_valr_edges() -> list[Edge]:
    """Fetch ZAR trading pairs from VALR (South Africa)."""
    now = time.monotonic()
    if _valr_cache["edges"] and (now - _valr_cache["ts"]) < VALR_TTL:
        return _valr_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://api.valr.com/v1/public/marketsummary")
            resp.raise_for_status()
            data = resp.json()

        for item in data:
            pair = item.get("currencyPair", "")
            if pair not in VALR_ZAR_PAIRS:
                continue
            last = item.get("lastTradedPrice")
            if not last:
                continue
            last = float(last)
            if not last:
                continue

            # Split pair: e.g. "BTCZAR" → BTC, ZAR
            base = pair[:-3]
            quote = pair[-3:]

            edges.append(Edge(
                from_currency=base,
                to_currency=quote,
                via="VALR",
                fee_pct=VALR_FEE,
                estimated_minutes=15,
                instructions=f"Sell {base} for {quote} on VALR",
                exchange_rate=last,
            ))
            edges.append(Edge(
                from_currency=quote,
                to_currency=base,
                via="VALR",
                fee_pct=VALR_FEE,
                estimated_minutes=15,
                instructions=f"Buy {base} with {quote} on VALR",
                exchange_rate=1.0 / last,
            ))

        _valr_cache["edges"] = edges
        _valr_cache["ts"] = now
        logger.info(f"VALR: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"VALR adapter failed: {e}")
        return _valr_cache["edges"]

    return edges


# ── CoinDCX (India) ─────────────────────────────────────────────────────

COINDCX_INR_MARKETS = {"BTCINR", "ETHINR", "USDTINR", "USDCINR"}
COINDCX_FEE = 0.50


async def get_coindcx_edges() -> list[Edge]:
    """Fetch INR trading pairs from CoinDCX (India)."""
    now = time.monotonic()
    if _coindcx_cache["edges"] and (now - _coindcx_cache["ts"]) < COINDCX_TTL:
        return _coindcx_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://api.coindcx.com/exchange/ticker")
            resp.raise_for_status()
            data = resp.json()

        for item in data:
            market = item.get("market", "")
            if market not in COINDCX_INR_MARKETS:
                continue
            last = item.get("last_price")
            if not last:
                continue
            last = float(last)
            if not last:
                continue

            # Split: "BTCINR" → BTC, INR
            base = market[:-3]
            quote = market[-3:]

            edges.append(Edge(
                from_currency=base,
                to_currency=quote,
                via="CoinDCX",
                fee_pct=COINDCX_FEE,
                estimated_minutes=15,
                instructions=f"Sell {base} for {quote} on CoinDCX",
                exchange_rate=last,
            ))
            edges.append(Edge(
                from_currency=quote,
                to_currency=base,
                via="CoinDCX",
                fee_pct=COINDCX_FEE,
                estimated_minutes=15,
                instructions=f"Buy {base} with {quote} on CoinDCX",
                exchange_rate=1.0 / last,
            ))

        _coindcx_cache["edges"] = edges
        _coindcx_cache["ts"] = now
        logger.info(f"CoinDCX: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"CoinDCX adapter failed: {e}")
        return _coindcx_cache["edges"]

    return edges


# ── WazirX (India) ───────────────────────────────────────────────────────

WAZIRX_INR_SYMBOLS = {"btcinr", "ethinr", "usdtinr"}
WAZIRX_FEE = 0.40


async def get_wazirx_edges() -> list[Edge]:
    """Fetch INR trading pairs from WazirX (India)."""
    now = time.monotonic()
    if _wazirx_cache["edges"] and (now - _wazirx_cache["ts"]) < WAZIRX_TTL:
        return _wazirx_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://api.wazirx.com/sapi/v1/tickers/24hr")
            resp.raise_for_status()
            data = resp.json()

        for item in data:
            symbol = item.get("symbol", "")
            if symbol not in WAZIRX_INR_SYMBOLS:
                continue
            last = item.get("lastPrice")
            if not last:
                continue
            last = float(last)
            if not last:
                continue

            # Split: "btcinr" → BTC, INR
            base = symbol[:-3].upper()
            quote = symbol[-3:].upper()

            edges.append(Edge(
                from_currency=base,
                to_currency=quote,
                via="WazirX",
                fee_pct=WAZIRX_FEE,
                estimated_minutes=15,
                instructions=f"Sell {base} for {quote} on WazirX",
                exchange_rate=last,
            ))
            edges.append(Edge(
                from_currency=quote,
                to_currency=base,
                via="WazirX",
                fee_pct=WAZIRX_FEE,
                estimated_minutes=15,
                instructions=f"Buy {base} with {quote} on WazirX",
                exchange_rate=1.0 / last,
            ))

        _wazirx_cache["edges"] = edges
        _wazirx_cache["ts"] = now
        logger.info(f"WazirX: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"WazirX adapter failed: {e}")
        return _wazirx_cache["edges"]

    return edges


# ── SatoshiTango (Argentina) ─────────────────────────────────────────────

SATOSHITANGO_ASSETS = ["BTC", "ETH", "USDT", "USDC", "DAI"]
SATOSHITANGO_FEE = 1.0


async def get_satoshitango_edges() -> list[Edge]:
    """Fetch crypto/ARS rates from SatoshiTango (Argentina)."""
    now = time.monotonic()
    if _satoshitango_cache["edges"] and (now - _satoshitango_cache["ts"]) < SATOSHITANGO_TTL:
        return _satoshitango_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://api.satoshitango.com/v3/ticker/ARS")
            resp.raise_for_status()
            data = resp.json()

        ticker = data.get("data", {}).get("ticker", {})
        for asset in SATOSHITANGO_ASSETS:
            info = ticker.get(asset)
            if not info:
                continue
            # who sells to the venue is paid its bid; who buys from it pays its ask
            bid, ask = float(info.get("bid") or 0), float(info.get("ask") or 0)
            if bid <= 0 or ask <= 0:
                continue

            edges.append(Edge(
                from_currency=asset,
                to_currency="ARS",
                via="SatoshiTango",
                fee_pct=SATOSHITANGO_FEE,
                estimated_minutes=10,
                instructions=f"Sell {asset} for ARS on SatoshiTango",
                exchange_rate=bid,
            ))
            edges.append(Edge(
                from_currency="ARS",
                to_currency=asset,
                via="SatoshiTango",
                fee_pct=SATOSHITANGO_FEE,
                estimated_minutes=10,
                instructions=f"Buy {asset} with ARS on SatoshiTango",
                exchange_rate=1.0 / ask,
            ))

        _satoshitango_cache["edges"] = edges
        _satoshitango_cache["ts"] = now
        logger.info(f"SatoshiTango: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"SatoshiTango adapter failed: {e}")
        return _satoshitango_cache["edges"]

    return edges


# ── FloatRates (FX fallback) ─────────────────────────────────────────────


async def get_floatrates_edges() -> list[Edge]:
    """Fetch daily FX rates from FloatRates (additional fallback)."""
    now = time.monotonic()
    if _floatrates_cache["edges"] and (now - _floatrates_cache["ts"]) < FLOATRATES_TTL:
        return _floatrates_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://www.floatrates.com/daily/usd.json")
            resp.raise_for_status()
            data = resp.json()

        for currency_lower, info in data.items():
            if not isinstance(info, dict):
                continue
            rate = info.get("rate")
            if not rate:
                continue
            edges.append(Edge(
                from_currency="USD",
                to_currency=currency_lower.upper(),
                via="Market rate",
                fee_pct=0.5,
                estimated_minutes=0,
                instructions="Market rate conversion — verify actual cost with your bank or exchange (~est. 0.5% typical spread)",
                exchange_rate=float(rate),
            ))

        _floatrates_cache["edges"] = edges
        _floatrates_cache["ts"] = now
        logger.info(f"FloatRates: loaded {len(edges)} reference edges")
    except Exception as e:
        logger.warning(f"FloatRates adapter failed: {e}")
        return _floatrates_cache["edges"]

    return edges


# ── Binance P2P (live rates) ─────────────────────────────────────────────

BINANCE_P2P_FIATS = ["MXN", "ARS", "NGN", "COP", "VES", "BRL", "KES", "GHS", "PKR", "BDT", "TRY", "UAH"]
BINANCE_P2P_URL = "https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search"
BINANCE_P2P_HEADERS = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}


def _median(values: list[float]) -> float:
    """Return the median of a sorted list of floats."""
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    if n % 2 == 1:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2]) / 2


async def _fetch_binance_p2p_prices(
    client: httpx.AsyncClient, fiat: str, trade_type: str,
) -> float | None:
    """Fetch top-5 P2P prices for a fiat/tradeType and return the median price."""
    try:
        body = {
            "fiat": fiat,
            "page": 1,
            "rows": 5,
            "tradeType": trade_type,
            "asset": "USDT",
            "payTypes": [],
            "publisherType": None,
        }
        resp = await client.post(BINANCE_P2P_URL, json=body)
        resp.raise_for_status()
        data = resp.json()

        prices = []
        for item in data.get("data", []):
            adv = item.get("adv", {})
            price = adv.get("price")
            if price:
                prices.append(float(price))

        if not prices:
            return None
        return _median(prices)
    except Exception as e:
        logger.debug(f"Binance P2P {fiat} {trade_type} failed: {e}")
        return None


async def get_binance_p2p_edges() -> list[Edge]:
    """Fetch live P2P USDT rates from Binance for emerging market currencies."""
    now = time.monotonic()
    if _binance_p2p_cache["edges"] and (now - _binance_p2p_cache["ts"]) < BINANCE_P2P_TTL:
        return _binance_p2p_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=BINANCE_P2P_HEADERS, timeout=20) as client:
            # Fetch BUY and SELL prices for all fiats in parallel
            tasks = []
            for fiat in BINANCE_P2P_FIATS:
                tasks.append(_fetch_binance_p2p_prices(client, fiat, "BUY"))
                tasks.append(_fetch_binance_p2p_prices(client, fiat, "SELL"))

            results = await asyncio.gather(*tasks, return_exceptions=True)

        # results: [MXN_BUY, MXN_SELL, ARS_BUY, ARS_SELL, ...]
        for i, fiat in enumerate(BINANCE_P2P_FIATS):
            buy_price = results[i * 2] if not isinstance(results[i * 2], Exception) else None
            sell_price = results[i * 2 + 1] if not isinstance(results[i * 2 + 1], Exception) else None

            # BUY price = price users pay in FIAT to buy USDT → FIAT→USDT edge
            if buy_price and buy_price > 0:
                edges.append(Edge(
                    from_currency=fiat,
                    to_currency="USDT",
                    via="Binance P2P (live)",
                    fee_pct=0.0,
                    estimated_minutes=30,
                    instructions=f"Buy USDT with {fiat} on Binance P2P",
                    exchange_rate=1.0 / buy_price,
                ))

            # SELL price = price users get in FIAT for selling USDT → USDT→FIAT edge
            if sell_price and sell_price > 0:
                edges.append(Edge(
                    from_currency="USDT",
                    to_currency=fiat,
                    via="Binance P2P (live)",
                    fee_pct=0.0,
                    estimated_minutes=30,
                    instructions=f"Sell USDT for {fiat} on Binance P2P",
                    exchange_rate=sell_price,
                ))

        _binance_p2p_cache["edges"] = edges
        _binance_p2p_cache["ts"] = now
        logger.info(f"Binance P2P: loaded {len(edges)} edges for {len(BINANCE_P2P_FIATS)} fiats")
    except Exception as e:
        logger.warning(f"Binance P2P adapter failed: {e}")
        return _binance_p2p_cache["edges"]

    return edges


# ── TCMB (Turkey Central Bank) ─────────────────────────────────────────────


def _tcmb_ssl_context() -> ssl.SSLContext:
    """tcmb.gov.tr stopped sending its intermediate (Dec 2026), so supply it.

    The chain is still fully verified up to a root in certifi's store.
    The intermediate (GeoTrust EV RSA CA G2) is valid until 2030-07-02; their site certificate ends 2027-01-21,
    so if this source goes stale then, read the new issuer with `openssl s_client` and replace the file.
    """
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cafile=str(Path(__file__).parent / "certs" / "geotrust-ev-rsa-g2.pem"))
    return ctx


async def get_tcmb_edges() -> list[Edge]:
    """Fetch official USD/TRY rate from Turkey Central Bank XML feed."""
    now = time.monotonic()
    if _tcmb_cache["edges"] and (now - _tcmb_cache["ts"]) < TCMB_TTL:
        return _tcmb_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15, verify=_tcmb_ssl_context()) as client:
            resp = await client.get("https://www.tcmb.gov.tr/kurlar/today.xml")
            resp.raise_for_status()

        root = ET.fromstring(resp.text)
        # XML structure: <Tarih_Date> > <Currency CurrencyCode="USD"> > <ForexSelling>
        for currency in root.findall(".//Currency"):
            code = currency.get("CurrencyCode", "")
            if code != "USD":
                continue
            forex_selling = currency.findtext("ForexSelling")
            if forex_selling:
                rate = float(forex_selling.replace(",", "."))
                if rate > 0:
                    edges.append(Edge(
                        from_currency="USD",
                        to_currency="TRY",
                        via="TCMB (TR)",
                        fee_pct=0.0,
                        estimated_minutes=0,
                        instructions="Turkish Central Bank official rate — reference only",
                        exchange_rate=rate,
                    ))
                    break

        _tcmb_cache["edges"] = edges
        _tcmb_cache["ts"] = now
        logger.info(f"TCMB: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"TCMB adapter failed: {e}")
        return _tcmb_cache["edges"]

    return edges


# ── NRB (Nepal Rastra Bank) ────────────────────────────────────────────────


def _nrb_ssl_context() -> ssl.SSLContext:
    """nrb.org.np serves the wrong intermediate, so supply the right one.

    The chain is still fully verified up to a root in certifi's store.
    """
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cafile=str(Path(__file__).parent / "certs" / "sectigo-dv-r36.pem"))
    return ctx


def _nrb_usd_rate(data: dict) -> float | None:
    """Latest published NPR-per-USD sell rate from NRB's forex payload."""
    for day in data.get("data", {}).get("payload", []):
        for entry in day.get("rates", []):
            currency = entry.get("currency", {})
            if currency.get("iso3") == "USD" and entry.get("sell"):
                return float(entry["sell"]) / (currency.get("unit") or 1)
    return None


async def get_nrb_edges() -> list[Edge]:
    """Fetch official USD/NPR rate from Nepal Rastra Bank JSON API."""
    now = time.monotonic()
    if _nrb_cache["edges"] and (now - _nrb_cache["ts"]) < NRB_TTL:
        return _nrb_cache["edges"]

    edges: list[Edge] = []
    today = datetime.now(timezone.utc).date()
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15, verify=_nrb_ssl_context()) as client:
            resp = await client.get(
                "https://www.nrb.org.np/api/forex/v1/rates",
                params={"per_page": 5, "page": 1, "from": str(today - timedelta(days=5)), "to": str(today)},
            )
            resp.raise_for_status()
            data = resp.json()

        usd_rate = _nrb_usd_rate(data)

        if usd_rate and usd_rate > 0:
            edges.append(Edge(
                from_currency="USD",
                to_currency="NPR",
                via="NRB (NP)",
                fee_pct=0.0,
                estimated_minutes=0,
                instructions="Nepal Rastra Bank official rate — reference only",
                exchange_rate=usd_rate,
            ))
        else:
            logger.debug(f"NRB: could not find USD rate in response keys={list(data.keys()) if isinstance(data, dict) else type(data)}")

        _nrb_cache["edges"] = edges
        _nrb_cache["ts"] = now
        logger.info(f"NRB: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"NRB adapter failed: {e}")
        return _nrb_cache["edges"]

    return edges


# ── NBP (National Bank of Poland) ──────────────────────────────────────────


async def get_nbp_edges() -> list[Edge]:
    """Fetch official USD/PLN and EUR/PLN rates from National Bank of Poland."""
    now = time.monotonic()
    if _nbp_cache["edges"] and (now - _nbp_cache["ts"]) < NBP_TTL:
        return _nbp_cache["edges"]

    edges: list[Edge] = []
    try:
        # NBP Table A = average exchange rates
        async with httpx.AsyncClient(headers={**HEADERS, "Accept": "application/json"}, timeout=15) as client:
            resp = await client.get(
                "https://api.nbp.pl/api/exchangerates/tables/A/?format=json"
            )
            resp.raise_for_status()
            data = resp.json()

        # Response: [{"table":"A","no":"...","effectiveDate":"...","rates":[{"currency":"...","code":"USD","mid":4.1234}]}]
        if data and isinstance(data, list):
            rates = data[0].get("rates", [])
            for rate_entry in rates:
                code = rate_entry.get("code", "")
                mid = rate_entry.get("mid")
                if code in ("USD", "EUR", "GBP", "CHF") and mid:
                    rate = float(mid)
                    if rate > 0:
                        edges.append(Edge(
                            from_currency=code,
                            to_currency="PLN",
                            via="NBP (PL)",
                            fee_pct=0.0,
                            estimated_minutes=0,
                            instructions="National Bank of Poland official rate — reference only",
                            exchange_rate=rate,
                        ))

        _nbp_cache["edges"] = edges
        _nbp_cache["ts"] = now
        logger.info(f"NBP: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"NBP adapter failed: {e}")
        return _nbp_cache["edges"]

    return edges


# ── CNB (Czech National Bank) ──────────────────────────────────────────────


async def get_cnb_edges() -> list[Edge]:
    """Fetch official USD/CZK and EUR/CZK rates from Czech National Bank."""
    now = time.monotonic()
    if _cnb_cache["edges"] and (now - _cnb_cache["ts"]) < CNB_TTL:
        return _cnb_cache["edges"]

    edges: list[Edge] = []
    try:
        # CNB daily rates text format (pipe-delimited)
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get(
                "https://www.cnb.cz/cs/financni-trhy/devizovy-trh/kurzy-devizoveho-trhu/kurzy-devizoveho-trhu/denni_kurz.txt"
            )
            resp.raise_for_status()

        # Format: header lines, then "country|currency|amount|code|rate"
        # e.g. "USA|dolar|1|USD|23,456"
        wanted = {"USD", "EUR", "GBP", "CHF"}
        for line in resp.text.strip().split("\n")[2:]:  # skip date + header
            parts = line.split("|")
            if len(parts) >= 5:
                code = parts[3].strip()
                if code in wanted:
                    amount = int(parts[2].strip())
                    rate_str = parts[4].strip().replace(",", ".")
                    rate = float(rate_str) / amount
                    if rate > 0:
                        edges.append(Edge(
                            from_currency=code,
                            to_currency="CZK",
                            via="CNB (CZ)",
                            fee_pct=0.0,
                            estimated_minutes=0,
                            instructions="Czech National Bank official rate — reference only",
                            exchange_rate=rate,
                        ))

        _cnb_cache["edges"] = edges
        _cnb_cache["ts"] = now
        logger.info(f"CNB: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"CNB adapter failed: {e}")
        return _cnb_cache["edges"]

    return edges


# ── NBU (National Bank of Ukraine) ─────────────────────────────────────────


async def get_nbu_edges() -> list[Edge]:
    """Fetch official USD/UAH rate from National Bank of Ukraine JSON API."""
    now = time.monotonic()
    if _nbu_cache["edges"] and (now - _nbu_cache["ts"]) < NBU_TTL:
        return _nbu_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get(
                "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?json"
            )
            resp.raise_for_status()
            data = resp.json()

        # Response: [{"r030":840,"txt":"Долар США","rate":41.2345,"cc":"USD","exchangedate":"23.03.2026"}, ...]
        wanted = {"USD", "EUR", "GBP", "CHF", "PLN"}
        if isinstance(data, list):
            for entry in data:
                cc = entry.get("cc", "")
                if cc in wanted:
                    rate = entry.get("rate")
                    if rate and float(rate) > 0:
                        edges.append(Edge(
                            from_currency=cc,
                            to_currency="UAH",
                            via="NBU (UA)",
                            fee_pct=0.0,
                            estimated_minutes=0,
                            instructions="National Bank of Ukraine official rate — reference only",
                            exchange_rate=float(rate),
                        ))

        _nbu_cache["edges"] = edges
        _nbu_cache["ts"] = now
        logger.info(f"NBU: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"NBU adapter failed: {e}")
        return _nbu_cache["edges"]

    return edges


# ── NBG (National Bank of Georgia) ─────────────────────────────────────────


async def get_nbg_edges() -> list[Edge]:
    """Fetch official USD/GEL rate from National Bank of Georgia JSON API."""
    now = time.monotonic()
    if _nbg_cache["edges"] and (now - _nbg_cache["ts"]) < NBG_TTL:
        return _nbg_cache["edges"]

    edges: list[Edge] = []
    try:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        async with httpx.AsyncClient(headers=HEADERS, timeout=15, follow_redirects=True) as client:
            # Try the newer API endpoint first
            resp = await client.get(
                f"https://nbg.gov.ge/gw/api/ct/monetarypolicy/currencies/en/json/?date={today}"
            )
            if resp.status_code != 200:
                # Fallback to older endpoint
                resp = await client.get(
                    "https://nbg.gov.ge/gw/api/ct/monetarypolicy/currencies/en/json/"
                )
            resp.raise_for_status()
            data = resp.json()

        # Response: [{"currencies":[{"code":"USD","quantity":1,"rate":2.7123,...}],...}]
        # or flat: [{"code":"USD","quantity":1,"rate":2.7123,...}]
        wanted = {"USD", "EUR", "GBP"}
        currencies = []
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    # Nested structure
                    if "currencies" in item:
                        currencies.extend(item["currencies"])
                    # Flat structure
                    elif "code" in item:
                        currencies.append(item)

        for entry in currencies:
            code = entry.get("code", "")
            if code in wanted:
                rate = entry.get("rate")
                quantity = entry.get("quantity", 1)
                if rate and quantity:
                    effective_rate = float(rate) / int(quantity)
                    if effective_rate > 0:
                        edges.append(Edge(
                            from_currency=code,
                            to_currency="GEL",
                            via="NBG (GE)",
                            fee_pct=0.0,
                            estimated_minutes=0,
                            instructions="National Bank of Georgia official rate — reference only",
                            exchange_rate=effective_rate,
                        ))

        _nbg_cache["edges"] = edges
        _nbg_cache["ts"] = now
        logger.info(f"NBG: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"NBG adapter failed: {e}")
        return _nbg_cache["edges"]

    return edges


# ── BOI (Bank of Israel) ───────────────────────────────────────────────────


async def get_boi_edges() -> list[Edge]:
    """Fetch official USD/ILS rate from Bank of Israel XML feed."""
    now = time.monotonic()
    if _boi_cache["edges"] and (now - _boi_cache["ts"]) < BOI_TTL:
        return _boi_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get(
                "https://www.boi.org.il/PublicApi/GetExchangeRates?asXml=false"
            )
            resp.raise_for_status()
            data = resp.json()

        # Response: {"exchangeRates": [{"key":"USD","currentExchangeRate":3.6123,...}, ...]}
        wanted = {"USD", "EUR", "GBP"}
        ex_rates = data.get("exchangeRates", [])
        for entry in ex_rates:
            code = entry.get("key", "")
            if code in wanted:
                rate = entry.get("currentExchangeRate")
                unit = entry.get("unit", 1)
                if rate and unit:
                    effective_rate = float(rate) / int(unit)
                    if effective_rate > 0:
                        edges.append(Edge(
                            from_currency=code,
                            to_currency="ILS",
                            via="BOI (IL)",
                            fee_pct=0.0,
                            estimated_minutes=0,
                            instructions="Bank of Israel official rate — reference only",
                            exchange_rate=effective_rate,
                        ))

        _boi_cache["edges"] = edges
        _boi_cache["ts"] = now
        logger.info(f"BOI: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"BOI adapter failed: {e}")
        return _boi_cache["edges"]

    return edges


# ── BNR (National Bank of Romania) ─────────────────────────────────────────


async def get_bnr_edges() -> list[Edge]:
    """Fetch official USD/RON and EUR/RON rates from National Bank of Romania XML."""
    now = time.monotonic()
    if _bnr_cache["edges"] and (now - _bnr_cache["ts"]) < BNR_TTL:
        return _bnr_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get(
                "https://curs.bnr.ro/nbrfxrates.xml"
            )
            resp.raise_for_status()

        root = ET.fromstring(resp.text)
        wanted = {"USD", "EUR", "GBP", "CHF"}
        for rate_elem in root.findall(".//{*}Rate"):
            code = rate_elem.get("currency", "")
            if code in wanted and rate_elem.text:
                multiplier = int(rate_elem.get("multiplier", "1"))
                rate = float(rate_elem.text) / multiplier
                if rate > 0:
                    edges.append(Edge(
                        from_currency=code,
                        to_currency="RON",
                        via="BNR (RO)",
                        fee_pct=0.0,
                        estimated_minutes=0,
                        instructions="National Bank of Romania official rate — reference only",
                        exchange_rate=rate,
                    ))

        _bnr_cache["edges"] = edges
        _bnr_cache["ts"] = now
        logger.info(f"BNR: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"BNR adapter failed: {e}")
        return _bnr_cache["edges"]

    return edges


# ── CBR (Central Bank of Russia) ───────────────────────────────────────────


async def get_cbr_edges() -> list[Edge]:
    """Fetch official USD/RUB rate from Central Bank of Russia (via JSON mirror)."""
    now = time.monotonic()
    if _cbr_cache["edges"] and (now - _cbr_cache["ts"]) < CBR_TTL:
        return _cbr_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            # Use the well-known JSON mirror (official XML blocks non-browser agents)
            resp = await client.get(
                "https://www.cbr-xml-daily.ru/daily_json.js"
            )
            resp.raise_for_status()
            data = resp.json()

        # Response: {"Date":"...","Valute":{"USD":{"ID":"...","NumCode":"840","CharCode":"USD","Nominal":1,"Name":"...","Value":84.1234,"Previous":...},...}}
        valute = data.get("Valute", {})
        wanted = {"USD", "EUR", "GBP", "CNY"}
        for code in wanted:
            entry = valute.get(code)
            if entry:
                nominal = entry.get("Nominal", 1)
                value = entry.get("Value")
                if value and nominal:
                    rate = float(value) / int(nominal)
                    if rate > 0:
                        edges.append(Edge(
                            from_currency=code,
                            to_currency="RUB",
                            via="CBR (RU)",
                            fee_pct=0.0,
                            estimated_minutes=0,
                            instructions="Central Bank of Russia official rate — reference only",
                            exchange_rate=rate,
                        ))

        _cbr_cache["edges"] = edges
        _cbr_cache["ts"] = now
        logger.info(f"CBR: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"CBR adapter failed: {e}")
        return _cbr_cache["edges"]

    return edges


# ── Uphold ──────────────────────────────────────────────────────────────────

UPHOLD_BASE_CURRENCIES = {"USD", "EUR", "GBP"}
UPHOLD_FEE = 1.20


async def get_uphold_edges() -> list[Edge]:
    """Fetch live rates from Uphold public ticker API (no auth required)."""
    now = time.monotonic()
    if _uphold_cache["edges"] and (now - _uphold_cache["ts"]) < UPHOLD_TTL:
        return _uphold_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://api.uphold.com/v0/ticker")
            resp.raise_for_status()
            data = resp.json()

        for ticker in data:
            pair = ticker.get("pair", "")
            if len(pair) < 6:
                continue
            # Pair format: "USDMXN" — first 3 chars = base, rest = quote
            base = pair[:3]
            quote = pair[3:]
            if base not in UPHOLD_BASE_CURRENCIES:
                continue
            ask = float(ticker.get("ask", 0))
            bid = float(ticker.get("bid", 0))
            if not ask or not bid:
                continue

            # base → quote: the person sells base, so it is paid at the bid
            edges.append(Edge(
                from_currency=base,
                to_currency=quote,
                via="Uphold",
                fee_pct=UPHOLD_FEE,
                estimated_minutes=30,
                instructions=f"Convert {base} to {quote} on Uphold",
                exchange_rate=bid,
            ))
            # quote → base: the person buys base, at the ask
            edges.append(Edge(
                from_currency=quote,
                to_currency=base,
                via="Uphold",
                fee_pct=UPHOLD_FEE,
                estimated_minutes=30,
                instructions=f"Convert {quote} to {base} on Uphold",
                exchange_rate=1.0 / ask,
            ))

        _uphold_cache["edges"] = edges
        _uphold_cache["ts"] = now
        logger.info(f"Uphold: loaded {len(edges)} edges")
    except Exception as e:
        logger.warning(f"Uphold adapter failed: {e}")
        return _uphold_cache["edges"]

    return edges


# ── Coinbase (USD pairs) ─────────────────────────────────────────────────

COINBASE_PAIRS = ["BTC-USD", "ETH-USD", "USDT-USD"]
COINBASE_FEE = 0.60


async def get_coinbase_edges() -> list[Edge]:
    """Fetch live rates from Coinbase Exchange public ticker API."""
    now = time.monotonic()
    if _coinbase_cache["edges"] and (now - _coinbase_cache["ts"]) < COINBASE_TTL:
        return _coinbase_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            for pair in COINBASE_PAIRS:
                try:
                    url = f"https://api.exchange.coinbase.com/products/{pair}/ticker"
                    resp = await client.get(url)
                    resp.raise_for_status()
                    data = resp.json()

                    bid = float(data.get("bid", 0))
                    ask = float(data.get("ask", 0))
                    if not bid or not ask:
                        continue

                    base, quote = pair.split("-")
                    spread_pct = ((ask - bid) / ask) * 100
                    total_cost = round(COINBASE_FEE + spread_pct, 3)

                    edges.append(Edge(
                        from_currency=base,
                        to_currency=quote,
                        via="Coinbase",
                        fee_pct=total_cost,
                        estimated_minutes=15,
                        instructions=f"Sell {base} for {quote} on Coinbase",
                        exchange_rate=bid,
                    ))
                    edges.append(Edge(
                        from_currency=quote,
                        to_currency=base,
                        via="Coinbase",
                        fee_pct=total_cost,
                        estimated_minutes=15,
                        instructions=f"Buy {base} with {quote} on Coinbase",
                        exchange_rate=1.0 / ask,
                    ))
                except Exception as e:
                    logger.warning(f"Coinbase pair {pair} failed: {e}")

        _coinbase_cache["edges"] = edges
        _coinbase_cache["ts"] = now
        logger.info(f"Coinbase: loaded {len(edges)} edges from {len(COINBASE_PAIRS)} pairs")
    except Exception as e:
        logger.warning(f"Coinbase adapter failed: {e}")
        return _coinbase_cache["edges"]

    return edges


# ── Gemini (USD pairs) ───────────────────────────────────────────────────

GEMINI_PAIRS = {"btcusd": ("BTC", "USD"), "ethusd": ("ETH", "USD")}
GEMINI_FEE = 0.35


async def get_gemini_edges() -> list[Edge]:
    """Fetch live rates from Gemini public ticker API."""
    now = time.monotonic()
    if _gemini_cache["edges"] and (now - _gemini_cache["ts"]) < GEMINI_TTL:
        return _gemini_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            for symbol, (base, quote) in GEMINI_PAIRS.items():
                try:
                    url = f"https://api.gemini.com/v1/pubticker/{symbol}"
                    resp = await client.get(url)
                    resp.raise_for_status()
                    data = resp.json()

                    bid = float(data.get("bid", 0))
                    ask = float(data.get("ask", 0))
                    if not bid or not ask:
                        continue

                    spread_pct = ((ask - bid) / ask) * 100
                    total_cost = round(GEMINI_FEE + spread_pct, 3)

                    edges.append(Edge(
                        from_currency=base,
                        to_currency=quote,
                        via="Gemini",
                        fee_pct=total_cost,
                        estimated_minutes=15,
                        instructions=f"Sell {base} for {quote} on Gemini",
                        exchange_rate=bid,
                    ))
                    edges.append(Edge(
                        from_currency=quote,
                        to_currency=base,
                        via="Gemini",
                        fee_pct=total_cost,
                        estimated_minutes=15,
                        instructions=f"Buy {base} with {quote} on Gemini",
                        exchange_rate=1.0 / ask,
                    ))
                except Exception as e:
                    logger.warning(f"Gemini pair {symbol} failed: {e}")

        _gemini_cache["edges"] = edges
        _gemini_cache["ts"] = now
        logger.info(f"Gemini: loaded {len(edges)} edges from {len(GEMINI_PAIRS)} pairs")
    except Exception as e:
        logger.warning(f"Gemini adapter failed: {e}")
        return _gemini_cache["edges"]

    return edges


# ── Bithumb (KRW pairs) ─────────────────────────────────────────────────

BITHUMB_COINS = {"BTC", "ETH", "USDT", "XRP"}
BITHUMB_FEE = 0.25


async def get_bithumb_edges() -> list[Edge]:
    """Fetch live KRW rates from Bithumb public ticker API (single bulk call)."""
    now = time.monotonic()
    if _bithumb_cache["edges"] and (now - _bithumb_cache["ts"]) < BITHUMB_TTL:
        return _bithumb_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get("https://api.bithumb.com/public/ticker/ALL_KRW")
            resp.raise_for_status()
            data = resp.json()

        payload = data.get("data", {})
        for coin in BITHUMB_COINS:
            ticker = payload.get(coin)
            if not ticker:
                continue

            # Bithumb returns opening/closing/min/max plus buy/sell prices
            buy_price = float(ticker.get("buy_price", 0))   # best bid
            sell_price = float(ticker.get("sell_price", 0))  # best ask
            if not buy_price or not sell_price:
                # Fallback to closing_price if bid/ask missing
                closing = float(ticker.get("closing_price", 0))
                if not closing:
                    continue
                buy_price = closing
                sell_price = closing

            spread_pct = ((sell_price - buy_price) / sell_price) * 100 if sell_price > buy_price else 0
            total_cost = round(BITHUMB_FEE + spread_pct, 3)

            edges.append(Edge(
                from_currency=coin,
                to_currency="KRW",
                via="Bithumb",
                fee_pct=total_cost,
                estimated_minutes=15,
                instructions=f"Sell {coin} for KRW on Bithumb (Korean Won)",
                exchange_rate=buy_price,
            ))
            edges.append(Edge(
                from_currency="KRW",
                to_currency=coin,
                via="Bithumb",
                fee_pct=total_cost,
                estimated_minutes=15,
                instructions=f"Buy {coin} with KRW on Bithumb (Korean Won)",
                exchange_rate=1.0 / sell_price,
            ))

        _bithumb_cache["edges"] = edges
        _bithumb_cache["ts"] = now
        logger.info(f"Bithumb: loaded {len(edges)} edges for {len(BITHUMB_COINS)} KRW pairs")
    except Exception as e:
        logger.warning(f"Bithumb adapter failed: {e}")
        return _bithumb_cache["edges"]

    return edges


# ── Bitflyer (JPY pairs) ────────────────────────────────────────────────

BITFLYER_PRODUCTS = {"BTC_JPY": ("BTC", "JPY"), "ETH_JPY": ("ETH", "JPY")}
BITFLYER_FEE = 0.15


async def get_bitflyer_edges() -> list[Edge]:
    """Fetch live JPY rates from bitFlyer public ticker API."""
    now = time.monotonic()
    if _bitflyer_cache["edges"] and (now - _bitflyer_cache["ts"]) < BITFLYER_TTL:
        return _bitflyer_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            for product_code, (base, quote) in BITFLYER_PRODUCTS.items():
                try:
                    url = f"https://api.bitflyer.com/v1/ticker?product_code={product_code}"
                    resp = await client.get(url)
                    resp.raise_for_status()
                    data = resp.json()

                    best_bid = float(data.get("best_bid", 0))
                    best_ask = float(data.get("best_ask", 0))
                    if not best_bid or not best_ask:
                        # Fallback to ltp (last traded price)
                        ltp = float(data.get("ltp", 0))
                        if not ltp:
                            continue
                        best_bid = ltp
                        best_ask = ltp

                    spread_pct = ((best_ask - best_bid) / best_ask) * 100 if best_ask > best_bid else 0
                    total_cost = round(BITFLYER_FEE + spread_pct, 3)

                    edges.append(Edge(
                        from_currency=base,
                        to_currency=quote,
                        via="bitFlyer",
                        fee_pct=total_cost,
                        estimated_minutes=15,
                        instructions=f"Sell {base} for {quote} on bitFlyer (Japanese Yen)",
                        exchange_rate=best_bid,
                    ))
                    edges.append(Edge(
                        from_currency=quote,
                        to_currency=base,
                        via="bitFlyer",
                        fee_pct=total_cost,
                        estimated_minutes=15,
                        instructions=f"Buy {base} with {quote} on bitFlyer (Japanese Yen)",
                        exchange_rate=1.0 / best_ask,
                    ))
                except Exception as e:
                    logger.warning(f"bitFlyer product {product_code} failed: {e}")

        _bitflyer_cache["edges"] = edges
        _bitflyer_cache["ts"] = now
        logger.info(f"bitFlyer: loaded {len(edges)} edges from {len(BITFLYER_PRODUCTS)} products")
    except Exception as e:
        logger.warning(f"bitFlyer adapter failed: {e}")
        return _bitflyer_cache["edges"]

    return edges


# ── IndependentReserve (AUD pairs) ──────────────────────────────────────

INDEPENDENTRESERVE_PAIRS = [
    ("xbt", "aud", "BTC", "AUD"),
    ("eth", "aud", "ETH", "AUD"),
    ("usdt", "aud", "USDT", "AUD"),
    ("usdc", "aud", "USDC", "AUD"),
]
INDEPENDENTRESERVE_FEE = 0.50


async def get_independentreserve_edges() -> list[Edge]:
    """Fetch live AUD rates from IndependentReserve public market summary API."""
    now = time.monotonic()
    if _independentreserve_cache["edges"] and (now - _independentreserve_cache["ts"]) < INDEPENDENTRESERVE_TTL:
        return _independentreserve_cache["edges"]

    edges: list[Edge] = []
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            for primary, secondary, base, quote in INDEPENDENTRESERVE_PAIRS:
                try:
                    url = (
                        f"https://api.independentreserve.com/Public/GetMarketSummary"
                        f"?primaryCurrencyCode={primary}&secondaryCurrencyCode={secondary}"
                    )
                    resp = await client.get(url)
                    resp.raise_for_status()
                    data = resp.json()

                    best_bid = float(data.get("CurrentHighestBidPrice", 0))
                    best_ask = float(data.get("CurrentLowestOfferPrice", 0))
                    if not best_bid or not best_ask:
                        last = float(data.get("LastPrice", 0))
                        if not last:
                            continue
                        best_bid = last
                        best_ask = last

                    spread_pct = ((best_ask - best_bid) / best_ask) * 100 if best_ask > best_bid else 0
                    total_cost = round(INDEPENDENTRESERVE_FEE + spread_pct, 3)

                    edges.append(Edge(
                        from_currency=base,
                        to_currency=quote,
                        via="IndependentReserve",
                        fee_pct=total_cost,
                        estimated_minutes=20,
                        instructions=f"Sell {base} for {quote} on IndependentReserve (AUD)",
                        exchange_rate=best_bid,
                    ))
                    edges.append(Edge(
                        from_currency=quote,
                        to_currency=base,
                        via="IndependentReserve",
                        fee_pct=total_cost,
                        estimated_minutes=20,
                        instructions=f"Buy {base} with {quote} on IndependentReserve (AUD)",
                        exchange_rate=1.0 / best_ask,
                    ))
                except Exception as e:
                    logger.warning(f"IndependentReserve {base}/{quote} failed: {e}")

        _independentreserve_cache["edges"] = edges
        _independentreserve_cache["ts"] = now
        logger.info(f"IndependentReserve: loaded {len(edges)} edges from {len(INDEPENDENTRESERVE_PAIRS)} pairs")
    except Exception as e:
        logger.warning(f"IndependentReserve adapter failed: {e}")
        return _independentreserve_cache["edges"]

    return edges


# ── Coinpaprika (USDT reference) ─────────────────────────────────────────────

COINPAPRIKA_URL = "https://api.coinpaprika.com/v1/tickers/usdt-tether"
# Crypto quotes are skipped: this feed is a USDT->fiat reference only.
COINPAPRIKA_SKIP = {"BTC", "ETH"}


def parse_coinpaprika_edges(data: dict) -> list[Edge]:
    """Parse a Coinpaprika ticker payload into USDT<->fiat/USD reference edges."""
    edges: list[Edge] = []
    quotes = (data or {}).get("quotes") or {}
    for fiat, q in quotes.items():
        price = (q or {}).get("price")
        if fiat in COINPAPRIKA_SKIP or isinstance(price, bool):
            continue
        if not isinstance(price, (int, float)) or price <= 0:
            continue
        edges.append(Edge(
            from_currency="USDT", to_currency=fiat, via="Coinpaprika",
            fee_pct=0.0, estimated_minutes=5,
            instructions=f"Reference rate USDT\u2192{fiat} (Coinpaprika)",
            exchange_rate=price,
        ))
        edges.append(Edge(
            from_currency=fiat, to_currency="USDT", via="Coinpaprika",
            fee_pct=0.0, estimated_minutes=5,
            instructions=f"Reference rate {fiat}\u2192USDT (Coinpaprika)",
            exchange_rate=1.0 / price,
        ))
    return edges


async def get_coinpaprika_edges() -> list[Edge]:
    """Fetch the USDT reference price from Coinpaprika (free, keyless)."""
    now = time.monotonic()
    if _coinpaprika_cache["edges"] and (now - _coinpaprika_cache["ts"]) < COINPAPRIKA_TTL:
        return _coinpaprika_cache["edges"]
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get(COINPAPRIKA_URL)
            if resp.status_code != 200:
                return _coinpaprika_cache["edges"]
            edges = parse_coinpaprika_edges(resp.json())
        _coinpaprika_cache["edges"] = edges
        _coinpaprika_cache["ts"] = now
        logger.info(f"Coinpaprika: loaded {len(edges)} edges")
        return edges
    except Exception as e:
        logger.warning(f"Coinpaprika adapter failed: {e}")
        return _coinpaprika_cache["edges"]


# ── CoinLore (ETH/USD anchor) ────────────────────────────────────────────────

COINLORE_URL = "https://api.coinlore.net/api/ticker/?id=80"
COINLORE_SYMBOLS = {"ETH"}


def parse_coinlore_edges(data) -> list[Edge]:
    """Parse a CoinLore ticker payload (a list of one coin) into COIN<->USD edges."""
    edges: list[Edge] = []
    if not isinstance(data, list):
        return edges
    for coin in data:
        symbol = str((coin or {}).get("symbol", "")).upper()
        if symbol not in COINLORE_SYMBOLS:
            continue
        try:
            price = float(coin.get("price_usd"))
        except (TypeError, ValueError):
            continue
        if price <= 0:
            continue
        edges.append(Edge(
            from_currency=symbol, to_currency="USD", via="CoinLore",
            fee_pct=0.0, estimated_minutes=20,
            instructions=f"Market rate {symbol}\u2192USD (CoinLore)",
            exchange_rate=price,
        ))
        edges.append(Edge(
            from_currency="USD", to_currency=symbol, via="CoinLore",
            fee_pct=0.0, estimated_minutes=20,
            instructions=f"Market rate USD\u2192{symbol} (CoinLore)",
            exchange_rate=1.0 / price,
        ))
    return edges


async def get_coinlore_edges() -> list[Edge]:
    """Fetch the CoinLore USD anchor (free, keyless)."""
    now = time.monotonic()
    if _coinlore_cache["edges"] and (now - _coinlore_cache["ts"]) < COINLORE_TTL:
        return _coinlore_cache["edges"]
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15) as client:
            resp = await client.get(COINLORE_URL)
            if resp.status_code != 200:
                return _coinlore_cache["edges"]
            edges = parse_coinlore_edges(resp.json())
        _coinlore_cache["edges"] = edges
        _coinlore_cache["ts"] = now
        logger.info(f"CoinLore: loaded {len(edges)} edges")
        return edges
    except Exception as e:
        logger.warning(f"CoinLore adapter failed: {e}")
        return _coinlore_cache["edges"]
