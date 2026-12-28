"""Say in plain words where each route's number comes from, and how it compares with the market.

The site shows, per route, one of four states:

  live      every step is an answer a provider's own endpoint gave in the last cycle
  estimate  a step uses a fee from the provider's published price list (checked by hand)
  survey    a step uses the World Bank remittance price survey
  table     the rate is live, the fee comes from a hand-kept table (none today)

and a class (crypto/P2P vs bank or app transfer) so the page can filter. ``vs_market_pct``
compares what the receiver gets with the mid-market rate alone; it is left out where the
currency has parallel markets and there is no single market rate.
"""
from __future__ import annotations

from coinnect.freshness import ESTIMATE_VIAS

# currencies with an official and a parallel rate: no single market rate to compare with
PARALLEL_MARKET = frozenset({"ARS", "VES", "NGN", "LBP", "EGP", "ETB", "MMK", "ZWL", "SSP", "SDG"})
STABLE_AS_USD = frozenset({"USDT", "USDC", "DAI", "USDP", "TUSD", "FDUSD", "PYUSD"})

STATE_NOTES = {
    "live": "Quotes from the sources, answered in the last refresh cycle",
    "estimate": "Estimate, not live: published fee, checked by hand, on a daily reference rate",
    "survey": "World Bank price survey, not a live quote",
    "table": "The rate is live; the fee comes from a hand-kept table",
}


def _usd(code: str, usd: dict[str, float]) -> float | None:
    """Units of ``code`` per 1 USD, or None when the reference does not have it."""
    if code == "USD" or code in STABLE_AS_USD:
        return 1.0
    v = usd.get(code)
    return v if isinstance(v, (int, float)) and v > 0 else None


def market_rate(from_: str, to: str, usd: dict[str, float]) -> float | None:
    """Mid-market units of ``to`` per 1 ``from``; None when there is no single market rate."""
    if from_ in PARALLEL_MARKET or to in PARALLEL_MARKET:
        return None
    a, b = _usd(from_, usd), _usd(to, usd)
    if a is None or b is None:
        return None
    return b / a


def route_state(steps, kinds: dict[str, str]) -> tuple[str, str]:
    """(state, note) for a route; ``steps`` have .via and .instructions."""
    if any("World Bank" in (s.instructions or "") for s in steps):
        return "survey", STATE_NOTES["survey"]
    if any(kinds.get(s.via) == "estimate" or s.via in ESTIMATE_VIAS for s in steps):
        return "estimate", STATE_NOTES["estimate"]
    if any(kinds.get(s.via) == "fee_table" for s in steps):
        return "table", STATE_NOTES["table"]
    return "live", STATE_NOTES["live"]


def route_class(steps, kinds: dict[str, str]) -> str:
    """'transfer' for a bank or app (estimate-kind provider, Wise); otherwise 'crypto' (exchanges, P2P)."""
    if any((kinds.get(s.via) == "estimate" and "P2P" not in s.via and " DEX (" not in s.via) or s.via in ESTIMATE_VIAS or kinds.get(s.via) == "fee_table" for s in steps):
        return "transfer"
    return "crypto"


def vs_market_pct(they_receive: float, you_send: float, mid: float | None) -> float | None:
    if not mid or not you_send:
        return None
    return round((they_receive / (you_send * mid) - 1) * 100, 2)


# ── Source groups for the Sources page ────────────────────────────────────────

CENTRAL_BANKS = frozenset({
    "BCB PTAX (BR)", "BCRP (PE)", "BNR (RO)", "BOI (IL)", "Banguat (GT)", "CNB (CZ)", "NBG (GE)",
    "NBP (PL)", "NBU (UA)", "NRB (NP)", "TCMB (TR)", "TRM (CO)", "Banxico (MX)", "Banxico FIX (MX)",
    "BanRep (CO)", "BCCh (CL)", "BCP (PY)", "BCU (UY)", "BCCR (CR)", "Bank of Canada (CA)",
    "Official (AR)", "ECB (reference)", "Frankfurter (central banks)",
})
MARKET_FEEDS = frozenset({"Market rate", "CoinGecko (market)", "Yadio (P2P)", "Binance P2P (live)",
                          "Blue market (AR)", "Dolar Blue (AR)", "MEP (AR)", "CCL (AR)", "Parallel (LB)",
                          "FloatRates", "x-rates.com (mid-market)", "Frankfurter", "CurrencyAPI"})


def provider_group(name: str, kind: str) -> str:
    """Which block of the Sources page a provider belongs to."""
    if " DEX (" in name:
        return "exchange"
    if kind == "estimate":
        return "estimate"
    if name == "Wise" or kind == "fee_table":
        return "wise"
    if name in CENTRAL_BANKS:
        return "central_bank"
    if name in MARKET_FEEDS or name.endswith("(AR)") or name.endswith("(P2P)"):
        return "p2p"
    return "exchange"

# Sources we want but that give nothing today, and the plain reason. Shown on the Sources page
# only while they are absent from the live list; an entry goes away when its source answers.
KNOWN_OFF = {
    "Banxico (MX)": "free access key not set up",
}
