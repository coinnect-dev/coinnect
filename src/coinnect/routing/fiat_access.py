"""Which exchange takes which fiat from which country, and where we read it.

Pure table, no I/O. Three answers, never a guess:

  confirmed    the venue's own page says a person there can move that fiat in or out
  denied       the venue does not serve that country: its fiat legs are not offered as a route
  unconfirmed  we have not read it anywhere: the route stays, and the API says so
"""

from __future__ import annotations

import re
from functools import lru_cache

# (fiat, country) -> {venue: source}
CONFIRMED: dict[tuple[str, str], dict[str, str]] = {
    ("USD", "US"): dict.fromkeys(("kraken", "coinbase", "bitstamp", "gemini", "uphold"), "table of 2026-12-02, page not recorded"),
    # EU = the SEPA area, Spain included. Deposits arrive in 0 to 3 business days.
    ("EUR", "EU"): {"kraken": "https://support.kraken.com/articles/360000381846 (SEPA deposits, read 2026-12-28)"},
    ("MXN", "MX"): {
        "bitso": "https://bitso.com/mx/fees (MXN markets for Mexico, read 2026-12-28)",
        "binance": "https://www.binance.com/en/support/faq/(article: How to withdraw your MXN) "
                   "(SPEI withdrawal; seen through a search result, the page did not load for us, 2026-12-28)",
    },
}

DENIED: dict[tuple[str, str], dict[str, str]] = {
    ("USD", "US"): {
        "mexc": "https://www.mexc.com/terms (United States listed as prohibited; seen through a search result, 2026-12-28)",
        "binance": "table of 2026-12-02, page not recorded (binance.com, not Binance.US)",
        "bybit": "https://www.bybit.com/en/help-center/article/Service-Restricted-Countries (read 2026-12-28)",
        "kucoin": "https://www.kucoin.com/legal/terms-of-use (United States is a Restricted Location, read 2026-12-28)",
    },
}

# The country a corridor is assumed to start or end in when only its currency is known.
HOME = {"USD": "US", "EUR": "EU", "MXN": "MX"}
_SEPA = frozenset("ES FR DE IT PT NL BE IE AT FI GR LU MT CY SI SK EE LV LT HR".split())


@lru_cache(maxsize=1024)
def venue_key(via: str) -> str:
    """'Binance P2P (live)', 'binancep2p (CriptoYa)' and 'CriptoYa binancep2p (MXN)' are all Binance."""
    v = re.sub(r"\(.*?\)", " ", (via or "").lower()).strip().removeprefix("criptoya ").strip()
    v = re.sub(r"\s*p2p$", "", v).strip()
    return {"okex": "okx", "mexcglobal": "mexc"}.get(v, v)


def access(via: str, fiat: str, country: str) -> tuple[str, str]:
    """(confirmed | denied | unconfirmed, source)"""
    country = (country or "").strip().upper()
    if country in _SEPA:
        country = "EU"
    key, venue = ((fiat or "").strip().upper(), country), venue_key(via)
    for status, table in (("denied", DENIED), ("confirmed", CONFIRMED)):
        if venue in table.get(key, {}):
            return status, table[key][venue]
    return "unconfirmed", ""


def fiat_leg_allowed(exchange: str, fiat: str, country: str) -> bool:
    """False only when we have read that `exchange` does not serve `country`."""
    return access(exchange, fiat, country)[0] != "denied"


@lru_cache(maxsize=8192)
def leg_offered(via: str, from_currency: str, to_currency: str) -> bool:
    """May this step be offered, given the home country of any fiat it touches?"""
    return all(fiat_leg_allowed(via, c, HOME[c]) for c in (from_currency, to_currency) if c in HOME)


@lru_cache(maxsize=8192)
def venue_serves(via: str, currency: str) -> bool:
    """False when we have read that the venue does not serve the home country of ``currency``."""
    return currency not in HOME or fiat_leg_allowed(via, currency, HOME[currency])


def not_offered(edges: list, *currencies: str) -> list[dict]:
    """The venues that had a price for a currency of this corridor and were left out, with the reason, for the API answer."""
    priced = {(venue_key(e.via), c) for e in edges for c in (e.from_currency, e.to_currency) if c in currencies}
    return [{"venue": v, "currency": c, "country": HOME[c], "source": src}
            for c in dict.fromkeys(currencies) if c in HOME for v, src in sorted(DENIED.get((c, HOME[c]), {}).items())
            if (v, c) in priced]
