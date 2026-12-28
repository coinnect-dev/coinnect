"""Which exchange takes which fiat from which country, and where we read it.

Pure table, no I/O. Three answers, never a guess:

  confirmed    the venue's own page says a person there can move that fiat in or out
  denied       the venue does not serve that country: it is not offered to a sender there, on any step
  unconfirmed  we have not read it anywhere: the route stays, and the API says so
"""

from __future__ import annotations

import re
from functools import lru_cache

FIAT_HUBS = frozenset("""
    AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP
    BYN BZD CAD CDF CHF CLP CNY COP CRC CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP
    GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD ISK JMD JOD JPY KES KGS KHR
    KMF KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK
    MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RWF SAR
    SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SZL THB TJS TMT TND TOP TRY TTD TWD TZS
    UAH UGX USD UYU UZS VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL
""".split())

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
    ("ARS", "AR"): {"bitso": "https://support.bitso.com/hc/en-us/articles/33725399989396 (accounts for residents of Argentina, read 2026-12-28)"},
    ("PHP", "PH"): {"coins.ph": "https://support.coins.ph/hc/en-us/articles/42824766232217 (licensed there, read 2026-12-28)"},
}

DENIED: dict[tuple[str, str], dict[str, str]] = {
    ("USD", "US"): {
        "mexc": "https://www.mexc.com/terms (United States listed as prohibited; seen through a search result, 2026-12-28)",
        "binance": "table of 2026-12-02, page not recorded (binance.com, not Binance.US)",
        "bybit": "https://www.bybit.com/en/help-center/article/Service-Restricted-Countries (read 2026-12-28)",
        "gate": "https://www.gate.com/help/guide/faq/40959/restricted-locations (United States listed; Gate US is another company; "
                "seen through a search result, the page answers 403 to us, 2026-12-28)",
        "kucoin": "https://www.kucoin.com/legal/terms-of-use (United States is a Restricted Location, read 2026-12-28)",
    },
}

# Venues that only take residents of a few countries: {venue: (countries, source)}. Everyone else is denied.
LIMITED: dict[str, tuple[frozenset[str], str]] = {v: (frozenset(c.split()), src) for v, c, src in (
    # Kenya is left out: "New sign-ups are currently paused in Kenya".
    ("luno", "ZA NG MY ID", "https://guide.luno.com/hc/en-gb/articles/11035628803101 (read 2026-12-28)"),
    ("btcturk", "TR", "https://sso.btcturk.com/k/account/register (only residents of Türkiye; seen through a search result, "
                      "the page answers 403 to us, 2026-12-28)"),
    ("indodax", "ID", "https://help.indodax.com/hc/en-us/articles/40847819402649 (foreigners need a residence permit, read 2026-12-28)"),
    ("wazirx", "IN", "https://support.wazirx.com/hc/en-us/articles/360000654353 (no foreign documents, read 2026-12-28)"),
    ("bithumb", "KR", "https://support.bithumb.com/hc/ko/articles/51138614938649 (non-residents cannot be verified, read 2026-12-28)"),
    ("bitvavo", "EU BG CZ DK HU IS NO PL RO SE", "https://support.bitvavo.com/hc/en-us/articles/4405238046993 (SEPA residents, read 2026-12-28)"),
    ("independentreserve", "AU NZ SG EU GB CH NO SE DK IS CZ HU CA JP KR HK MO TW MY AE",
     "https://www.independentreserve.com/help/terms-and-conditions (only the countries of its getting-started page, read 2026-12-28)"),
    ("bitflyer", "JP", "https://bitflyer.com/en-jp/trading-requirements (customers must reside in Japan; seen through a search result, 2026-12-28)"),
    ("mercado bitcoin", "BR", "https://www.mercadobitcoin.com.br/termos-de-uso (no US persons; others need a Brazilian tax number, read 2026-12-28)"),
    ("satoshitango", "AR CL PE", "https://www.satoshitango.com/ (\"We are in 3 countries\", read 2026-12-28; which three: its blog, through a search result)"),
)}

# Venues open to most of the world that name the countries they refuse. Only countries whose currency we carry a price for.
REFUSES: dict[str, tuple[frozenset[str], str]] = {v: (frozenset(c.split()), src) for v, c, src in (
    ("valr", "US CA IN KZ RU UA", "https://support.valr.com/hc/en-us/articles/360020320351 (read 2026-12-28)"),
    ("coins.ph", "US GB TR BD CN EG GH HK KW MA NP QA", "https://support.coins.ph/hc/en-us/articles/42824766232217 (read 2026-12-28)"),
    ("bitso", "US", "https://bitso.com/blog/how-to-use-bitso-in-mexico/ (no accounts for US residents, read 2026-12-28)"),
    # no services, or no new accounts. In the US: not in New York, and no new accounts in Louisiana.
    ("uphold", "MX BR CA IN ID JP KE NG PH TH GH EG PK UA VN KR RU MA", "https://support.uphold.com/hc/en-us/articles/360026786712 (read 2026-12-28)"),
)}

# The country a corridor is assumed to start or end in when only its currency is known.
HOME = {"USD": "US", "EUR": "EU", "MXN": "MX"}
_SEPA = frozenset("ES FR DE IT PT NL BE IE AT FI GR LU MT CY SI SK EE LV LT HR".split())


@lru_cache(maxsize=1024)
def venue_key(via: str) -> str:
    """'Binance P2P (live)', 'binancep2p (CriptoYa)' and 'CriptoYa binancep2p (MXN)' are all Binance."""
    v = re.sub(r"\(.*?\)", " ", (via or "").lower()).strip().removeprefix("criptoya ").strip()
    v = re.sub(r"\s*p2p$", "", v).strip()
    return {"okex": "okx", "mexcglobal": "mexc", "bitsoalpha": "bitso"}.get(v, v)


def access(via: str, fiat: str, country: str) -> tuple[str, str]:
    """(confirmed | denied | unconfirmed, source)"""
    country = (country or "").strip().upper()
    if country in _SEPA:
        country = "EU"
    key, venue = ((fiat or "").strip().upper(), country), venue_key(via)
    for status, table in (("denied", DENIED), ("confirmed", CONFIRMED)):
        if venue in table.get(key, {}):
            return status, table[key][venue]
    if venue in LIMITED:
        countries, source = LIMITED[venue]
        return "confirmed" if key[1] in countries else "denied", source
    if venue in REFUSES and key[1] in REFUSES[venue][0]:
        return "denied", REFUSES[venue][1]
    return "unconfirmed", ""


def fiat_leg_allowed(exchange: str, fiat: str, country: str) -> bool:
    """False only when we have read that `exchange` does not serve `country`."""
    return access(exchange, fiat, country)[0] != "denied"


@lru_cache(maxsize=8192)
def venue_access(via: str, currency: str) -> str:
    """access() for the home country of ``currency``: ISO 4217 codes start with it. A coin has no home, so "" for it."""
    return access(via, currency, HOME.get(currency, currency[:2]))[0] if currency in FIAT_HUBS else ""


def leg_offered(via: str, from_currency: str, to_currency: str) -> bool:
    """May this step be offered, given the home country of any fiat it touches?"""
    return venue_serves(via, from_currency) and venue_serves(via, to_currency)


def venue_serves(via: str, currency: str) -> bool:
    """False when we have read that the venue does not serve the home country of ``currency``."""
    return venue_access(via, currency) != "denied"


def not_offered(edges: list, *currencies: str) -> list[dict]:
    """The venues that had a price for a currency of this corridor and were left out, with the reason, for the API answer."""
    priced = {(venue_key(e.via), c) for e in edges for c in (e.from_currency, e.to_currency) if c in currencies}
    return [{"venue": v, "currency": c, "country": HOME[c], "source": found[1]}
            for c in dict.fromkeys(currencies) if c in HOME for v in sorted(v for v, x in priced if x == c)
            if (found := access(v, c, HOME[c]))[0] == "denied"]
