"""The base exchange rate behind estimates, the sanity guard and the market comparison.

Daily reference rates, units per 1 USD, from sources whose terms let us publish them:

  1. Frankfurter v2, asking only for the European Central Bank and Banca d'Italia. Both allow free
     reuse with the source named (ecb.europa.eu disclaimer; bancaditalia.it/footer/copyright).
     The providers are named on purpose: Frankfurter's default blend includes banks that do not.
  2. For what they lack, FloatRates and then fawazahmed0/exchange-api (no terms against it).

A currency no source has stays missing: callers leave that price out, they never invent one.
"""
from __future__ import annotations

import logging
import math
import time
from datetime import date, timedelta

import httpx

from coinnect.routing.engine import FIAT_HUBS

logger = logging.getLogger(__name__)

FRANKFURTER_URL = "https://api.frankfurter.dev/v2/rates"
FRANKFURTER_PARAMS = {"base": "USD", "providers": "ECB,BDI"}
FLOATRATES_URL = "https://www.floatrates.com/daily/usd.json"
FAWAZ_URL = "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json"
HEADERS = {"User-Agent": "Coinnect/1.0 (coinnect.bot)"}

LABEL = "ECB and Banca d'Italia (via Frankfurter)"
TTL_S = 3600
MAX_AGE_S = 72 * 3600   # older than this after failed reads, it is not a price
MAX_ROW_DAYS = 10
AS_USD = frozenset({"USD", "USDT", "USDC", "DAI"})

# Compared once with the old reference on 2026-12-28: here the bank figure is the outlier.
PREFER = {"KWD": "fawaz",    # BDI 0.2984, Central Bank of Kuwait 0.3101
          "ERN": "fawaz",    # pegged at 15; BDI says 15.38
          "KYD": "fawaz",    # pegged at 0.8333; BDI says 0.82
          "SYP": "floatrates"}  # BDI 134.5, others about 122
# No base rate at all: ZWL is withdrawn and the figure left for it is meaningless; SDG has official and
# market rates far apart (old reference 459, every source today 600), so no single number is safe.
NEVER = frozenset({"ZWL", "SDG"})
# Currencies only. The gap fillers also price coins, and a coin must never get a "bank" rate.
CURRENCIES = (FIAT_HUBS | {"CLF", "CNH", "CUP", "FOK", "GGP", "HRK", "IMP", "IRR", "JEP", "KID",
                           "RUB", "SLL", "SYP", "TVD", "XCG", "XDR", "ZWG"}) - NEVER

_cache: dict = {"rates": {}, "ts": 0.0, "filled": {}}  # filled: code -> gap filler it came from
FILLER_NAMES = {"floatrates": "FloatRates", "fawaz": "fawazahmed0 currency-api"}


def _good(value) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value) and value > 0


def parse_frankfurter(rows: list) -> dict[str, float]:
    oldest = (date.today() - timedelta(days=MAX_ROW_DAYS)).isoformat()
    return {r["quote"]: float(r["rate"]) for r in rows
            if isinstance(r, dict) and _good(r.get("rate")) and str(r.get("date", "")) >= oldest}


def _number(value) -> float | None:
    """A rate that may arrive as text (FloatRates sometimes sends it so)."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if _good(value) else None


def parse_floatrates(data: dict) -> dict[str, float]:
    out = {str(r.get("code", "")).upper(): _number(r.get("rate")) for r in data.values() if isinstance(r, dict)}
    return {code: rate for code, rate in out.items() if rate}


def parse_fawaz(data: dict) -> dict[str, float]:
    return {k.upper(): float(v) for k, v in (data.get("usd") or {}).items() if len(k) == 3 and _good(v)}


def filled_from(bank: dict, floatrates: dict, fawaz: dict) -> dict[str, str]:
    """Which currencies of the merged table are not the banks' figure, and whose they are."""
    by_name = {"floatrates": floatrates, "fawaz": fawaz}
    out = {code: FILLER_NAMES["fawaz"] for code in fawaz if code not in bank}
    out.update({code: FILLER_NAMES["floatrates"] for code in floatrates if code not in bank})
    out.update({code: FILLER_NAMES[src] for code, src in PREFER.items() if code in by_name[src]})
    return out


def label(*codes: str) -> str:
    """Who the base rate of these currencies comes from, for showing next to the number."""
    names = [_cache["filled"].get(c, LABEL) for c in codes if c not in AS_USD]
    return " + ".join(dict.fromkeys(names)) or LABEL


def merge(bank: dict, floatrates: dict, fawaz: dict) -> dict[str, float]:
    by_name = {"floatrates": floatrates, "fawaz": fawaz}
    out = {**fawaz, **floatrates, **bank}
    for code, source in PREFER.items():
        if code in by_name[source]:
            out[code] = by_name[source][code]
    out = {code: rate for code, rate in out.items() if code in bank or code in CURRENCIES}
    for code in NEVER:
        out.pop(code, None)
    if out:
        out["USD"] = 1.0
    return out


async def _read(client: httpx.AsyncClient, url: str, parse, params: dict | None = None) -> dict[str, float]:
    try:
        r = await client.get(url, params=params)
        r.raise_for_status()
        return parse(r.json())
    except Exception as e:
        logger.warning(f"base rate source failed ({url.split('/')[2]}): {type(e).__name__}")
        return {}


async def usd_rates(client: httpx.AsyncClient | None = None) -> dict[str, float]:
    """{code: units per USD}, cached for an hour; {} when nothing recent enough was read."""
    now = time.monotonic()
    if _cache["rates"] and now - _cache["ts"] < TTL_S:
        return _cache["rates"]
    own = client is None
    client = client or httpx.AsyncClient(timeout=15, headers=HEADERS, follow_redirects=True)
    try:
        bank = await _read(client, FRANKFURTER_URL, parse_frankfurter, FRANKFURTER_PARAMS)
        # without the banks the older answer is better than a whole table from the gap fillers
        if bank or not _cache["rates"]:
            floatrates = await _read(client, FLOATRATES_URL, parse_floatrates)
            fawaz = await _read(client, FAWAZ_URL, parse_fawaz)
            rates = merge(bank, floatrates, fawaz)
            if rates:
                _cache.update(rates=rates, ts=now, filled=filled_from(bank, floatrates, fawaz))
    finally:
        if own:
            await client.aclose()
    return _cache["rates"] if _cache["rates"] and now - _cache["ts"] < MAX_AGE_S else {}


def cross(rates: dict[str, float], from_: str, to: str) -> float | None:
    """Units of ``to`` per 1 ``from_``; None when either side has no rate."""
    a = 1.0 if from_ in AS_USD else rates.get(from_)
    b = 1.0 if to in AS_USD else rates.get(to)
    return b / a if a and b else None


def age_s() -> float | None:
    """Seconds since the base rate was last read; None when never."""
    return round(time.monotonic() - _cache["ts"]) if _cache["ts"] else None
