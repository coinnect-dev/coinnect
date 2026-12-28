"""Companies whose terms do not let us publish their live rates without permission (checked 2026-12-28).

This is the one list. Nothing here is fetched, and a price carrying one of these names is dropped
again after every refresh, whichever feed brought it (CriptoYa re-publishes many exchanges), so a
new adapter or a refresh cannot bring one back. ``basis``: ``api_terms`` = an API or market data
agreement; ``general_terms`` = our reading of general website terms.

``mode`` says what the site may show for a company. ``off``: nothing. ``estimate``: our own number,
never theirs, built only from data that did not come from them (not their API, not a repost of it,
not our saved copies of their prices). Either way no live price is read. Every company is ``off``
today; ``estimate_for`` is where an estimate plugs in.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

API, GENERAL = "api_terms", "general_terms"
OFF, ESTIMATE = "off", "estimate"

# (name, words that identify it inside a source name, basis, terms URL, what the clause says); mode below
_ROWS = (
    ("Bitget", ("bitget", "bitgetp2p"), API, "https://www.bitget.com/support/articles/12560603797947",
     "Their API terms bar repackaging or reselling API data."),
    ("Kraken", ("kraken", "krakenp2p"), API, "https://docs-legacy.kraken.com/api/docs/guides/global-intro/",
     "Commercial use of data from their public endpoints needs prior permission."),
    ("OKX", ("okx", "okex", "okxp2p", "okexp2p"), API, "https://www.okx.com/help/okx-api-agreement",
     "Publishing or displaying their market data needs prior written consent."),
    ("KuCoin", ("kucoin", "kucoinp2p"), GENERAL, "https://www.kucoin.com/legal/terms-of-use",
     "Systematic collection of their content needs written permission."),
    ("HTX (Huobi)", ("htx", "huobi", "htxp2p", "huobip2p"), GENERAL, "https://www.htx.com/support/360000298561/",
     "Their terms bar publishing their databases on other sites."),
    ("Bybit", ("bybit", "bybitp2p"), API, "https://www.bybit.com/common-static/compliance/legal/BYBIT/df1923006718fbba8ba70d7d762b9866.pdf",
     "Their API terms bar commercial use of the API."),
    ("Crypto.com", ("cryptocom",), API, "https://static2.crypto.com/exchange/assets/documents/tnc.pdf",
     "Commercial use of their market data needs prior written consent."),
    ("Bitstamp", ("bitstamp",), API, "https://www.bitstamp.net/api/",
     "Commercial use of their data needs a signed data licence."),
    ("CoinDCX", ("coindcx",), API, "https://docs.coindcx.com/",
     "Their API terms bar redistributing or displaying market data."),
    ("Buda", ("buda",), GENERAL, "https://www.buda.com/terminos-y-condiciones",
     "Their terms bar collecting or distributing their prices commercially."),
    ("Foxbit", ("foxbit",), GENERAL, "https://foxbit.com.br/termos-de-uso/",
     "Reproduction needs prior written authorisation."),
    ("TCMB", ("tcmb",), GENERAL, "https://www.tcmb.gov.tr/wps/wcm/connect/EN/TCMB+EN/Bottom+Menu/Other/Disclaimer",
     "Commercial use of their information needs prior written permission."),
    ("TGJU", ("tgju",), GENERAL, "https://www.tgju.org/",
     "Copying their site content needs written consent."),
    ("ExchangeRate-API", ("erapi", "exchangerateapi"), API, "https://www.exchangerate-api.com/terms",
     "Their terms bar redistributing their data."),
)

_MODES: dict[str, str] = {}  # company -> ESTIMATE, once it has a method; anything absent is OFF

REMOVED = tuple({"name": n, "mode": _MODES.get(n, OFF), "basis": basis, "terms_url": url, "reason": why}
                for n, _, basis, url, why in _ROWS)
_WORDS = {word: n for n, words, *_ in _ROWS for word in words}


def company_of(source: str) -> str | None:
    """The removed company a source name points to: "okexp2p (AR)", "CriptoYa bybit (PEN)", "Kraken+Wise"."""
    text = (source or "").lower().replace("crypto.com", "cryptocom")
    return next((_WORDS[w] for w in re.findall(r"[a-z0-9]+", text) if w in _WORDS), None)


@dataclass(frozen=True)
class Estimate:
    """Our own number for one company and pair. ``basis`` says in words what it was computed from."""
    company: str
    from_currency: str
    to_currency: str
    value: float
    low: float
    high: float
    basis: str
    date: str  # YYYY-MM-DD of the data behind it


ESTIMATES: dict[tuple[str, str, str], Estimate] = {}  # (company, from, to); empty: none exists yet


def estimate_for(company: str, from_currency: str, to_currency: str) -> Estimate | None:
    """The estimate to show, or None; always None while the company is ``off``."""
    if not any(c["name"] == company and c["mode"] == ESTIMATE for c in REMOVED):
        return None
    return ESTIMATES.get((company, from_currency, to_currency))


def is_removed(source: str) -> bool:
    """True when no live price of this source may be read or shown, whatever its mode."""
    return company_of(source) is not None


def keep_edges(edges: list) -> list:
    return [e for e in edges if not is_removed(e.via)]


def keep_venues(rows: dict) -> dict:
    """For feeds keyed by exchange name (CriptoYa): drop removed ones before any median or best price."""
    return {name: row for name, row in (rows or {}).items() if not is_removed(name)}
