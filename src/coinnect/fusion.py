"""One market rate per corridor from several sources ("la fusion").

Many sources publish a reference rate: central banks (official), aggregators (ECB, FloatRates,
CurrencyAPI, Frankfurter) and our own mid-market feed. They differ by a little and sometimes by
a lot. The rule, per corridor, is:

  1. Candidates: every reference source that has the pair directly, or can cross it through USD
     (stablecoins count as USD). the base rate the sanity guard already reads (coinnect.base_rates),
     is one more candidate.
  2. Freshness: a source counts only if it answered recently: 2 hours for market feeds, 72 hours
     for central banks (they publish once a business day). Older answers are left out, not shown.
  3. Winner: the median of the fresh candidates. No single source wins, so one wrong feed cannot
     move the headline. The most recent central-bank rate is shown next to it as "official".
  4. Disagreement: spread = (max - min) / median.
       up to 0.5 %   agree      the headline is shown as is
       up to 3 %     differ     the headline is shown, with the band and who is at each end
       above 3 %     conflict   no single market rate: the band is shown, no "vs market" is computed
     Currencies with a parallel market (ARS, NGN, VES, ...) are always "parallel": the sources are
     listed, no single rate.
  5. Source shown: the page says how many sources, lists each with its rate and age, and credits
     them. A route's own "vs market" always uses this headline.
"""
from __future__ import annotations

import statistics

from coinnect import annotate, base_rates
from coinnect.routing.engine import REFERENCE_PROVIDERS

MARKET_FEEDS = frozenset({"Market rate", "ECB (reference)", "FloatRates", "x-rates.com (mid-market)",
                          "CoinGecko (market)", "Frankfurter", "CurrencyAPI"})
CENTRAL = frozenset(annotate.CENTRAL_BANKS) - {"Official (AR)"}
SOURCES = (MARKET_FEEDS | CENTRAL) & (REFERENCE_PROVIDERS | MARKET_FEEDS | CENTRAL)
MARKET_MAX_AGE_S = 2 * 3600
BANK_MAX_AGE_S = 72 * 3600
AGREE_PCT, CONFLICT_PCT = 0.5, 3.0
BASE = base_rates.LABEL

# A central bank's rate belongs to a corridor only when its own currency is one of the two ends:
# BanRep (Colombia) says nothing about USD -> MXN. Aggregators (ECB, Frankfurter) are not listed here
# and stay valid for any pair.
CENTRAL_CURRENCY = {
    "BCB PTAX (BR)": "BRL", "BCRP (PE)": "PEN", "BNR (RO)": "RON", "BOI (IL)": "ILS", "Banguat (GT)": "GTQ",
    "CNB (CZ)": "CZK", "NBG (GE)": "GEL", "NBP (PL)": "PLN", "NBU (UA)": "UAH", "NRB (NP)": "NPR",
    "TCMB (TR)": "TRY", "TRM (CO)": "COP", "Banxico (MX)": "MXN", "Banxico FIX (MX)": "MXN",
    "BanRep (CO)": "COP", "BCCh (CL)": "CLP", "BCP (PY)": "PYG", "BCU (UY)": "UYU", "BCCR (CR)": "CRC",
    "Bank of Canada (CA)": "CAD", "Official (AR)": "ARS",
}


def belongs_to_corridor(name: str, from_: str, to: str) -> bool:
    """False only for a national central bank whose currency is neither end of the corridor."""
    cur = CENTRAL_CURRENCY.get(name)
    return cur is None or cur in (from_, to)


_idx: dict = {"ts": None, "n": -1, "data": {}}


def _norm(code: str) -> str:
    return "USD" if code in annotate.STABLE_AS_USD else code


def index(edges: list, ts) -> dict[str, dict[tuple[str, str], float]]:
    """{source: {(from, to): rate}} for the reference sources, rebuilt once per refresh."""
    if _idx["ts"] == ts and _idx["n"] == len(edges):
        return _idx["data"]
    data: dict[str, dict] = {}
    for e in edges:
        if e.via in SOURCES and e.exchange_rate and e.exchange_rate > 0:
            data.setdefault(e.via, {})[(_norm(e.from_currency), _norm(e.to_currency))] = float(e.exchange_rate)
    _idx.update(ts=ts, n=len(edges), data=data)
    return data


def _pair(pairs: dict, f: str, t: str) -> float | None:
    if f == t:
        return 1.0
    if (f, t) in pairs:
        return pairs[(f, t)]
    if (t, f) in pairs:
        return 1.0 / pairs[(t, f)]
    a = pairs.get(("USD", f)) or (1.0 / pairs[(f, "USD")] if (f, "USD") in pairs else None)
    b = pairs.get(("USD", t)) or (1.0 / pairs[(t, "USD")] if (t, "USD") in pairs else None)
    if f == "USD":
        return b
    if t == "USD":
        return 1.0 / a if a else None
    return b / a if a and b else None


def fuse(idx: dict, ages: dict[str, float | None], from_: str, to: str,
         usd: dict[str, float] | None = None, er_age: float | None = None) -> dict | None:
    """The fused market rate for from_ -> to, or None when no source has the pair at all."""
    f, t = _norm(from_), _norm(to)
    if f == t:
        return None
    cands = []
    for name, pairs in idx.items():
        if not belongs_to_corridor(name, from_, to):
            continue
        rate = _pair(pairs, f, t)
        if not rate:
            continue
        age = ages.get(name)
        limit = BANK_MAX_AGE_S if name in CENTRAL else MARKET_MAX_AGE_S
        if age is not None and age > limit:
            continue
        cands.append({"name": name, "rate": rate, "age_seconds": age, "official": name in CENTRAL})
    if usd:
        a = 1.0 if f == "USD" else usd.get(f)
        b = 1.0 if t == "USD" else usd.get(t)
        name = base_rates.label(f, t)
        fresh = er_age is None or er_age <= MARKET_MAX_AGE_S
        if a and b and fresh and name not in {c["name"] for c in cands}:  # a gap filler is not counted twice
            cands.append({"name": name, "rate": b / a, "age_seconds": er_age, "official": False})
    if not cands:
        return None
    rates = [c["rate"] for c in cands]
    med = statistics.median(rates)
    spread = (max(rates) - min(rates)) / med * 100 if len(rates) > 1 else 0.0
    parallel = from_ in annotate.PARALLEL_MARKET or to in annotate.PARALLEL_MARKET
    if parallel:
        agreement = "parallel"
    elif spread <= AGREE_PCT:
        agreement = "agree"
    elif spread <= CONFLICT_PCT:
        agreement = "differ"
    else:
        agreement = "conflict"
    official = [c for c in cands if c["official"]]
    official.sort(key=lambda c: (c["age_seconds"] is None, c["age_seconds"] or 0))
    cands.sort(key=lambda c: c["rate"])
    return {
        "rate": None if agreement in ("parallel", "conflict") else round(med, 6),
        "median": round(med, 6),
        "n": len(cands),
        "spread_pct": round(spread, 2),
        "agreement": agreement,
        "official": ({"name": official[0]["name"], "rate": round(official[0]["rate"], 6)} if official else None),
        "sources": [{"name": c["name"], "rate": round(c["rate"], 6),
                     "age_seconds": None if c["age_seconds"] is None else round(c["age_seconds"]),
                     "official": c["official"]} for c in cands],
        "rule": "median of the fresh sources; official rate shown apart; band shown when they differ",
    }
