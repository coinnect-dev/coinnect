"""What each venue charges a new user, where we read it, and what our figure leaves out.

``fee_status`` of a step:

  included       the fee in our number is the one the venue publishes (first tier, taker)
  unverified     our number carries a fee, but we could not confirm it at the venue's own page or API
  not_included   the venue charges a fee that our number does not carry
"""
from __future__ import annotations

from coinnect.routing.fiat_access import HOME, access, venue_key
from coinnect.routing.roles import STABLE_BASES

# Taker, first tier, percent. Read 2026-12-28.
KRAKEN_CRYPTO_PCT = 0.80   # https://www.kraken.com/pro/fees, spot tier 1
KRAKEN_STABLE_PCT = 0.20   # same page: stablecoin as base, fiat against fiat, pegged pairs
BITSO_TAKER_PCT = {"MXN": 0.78, "ARS": 0.60}   # https://api.bitso.com/v3/available_books/ when it does not answer
BITSO_TAKER_DEFAULT = 0.78
FOXBIT_TAKER_PCT = 0.50    # https://api.foxbit.com.br/rest/v3/markets default_fees.taker
MERCADO_TAKER_PCT = 0.70   # https://www.mercadobitcoin.com.br/comissoes-prazos-limites (0.30 is the maker fee)
VALR_TAKER_PCT = 0.35      # https://support.valr.com/hc/en-us/articles/360015777451, fiat quote, tier 1
BUDA_TAKER_PCT = 0.80      # https://www.buda.com/api/v2/markets taker_fee, coins
BUDA_STABLE_PCT = 0.50     # same source, USDC and USDT markets
GEMINI_TAKER_PCT = 1.20    # https://www.gemini.com/fees/activetrader-fee-schedule, first tier (0.35 was wrong)
GEMINI_STABLE_PCT = 0.01   # same page: USDT and USDC against the dollar
# Coinbase Advanced, US entry tier. Its pages answer 403 to us; read through search results on 2026-12-28.
COINBASE_TAKER_PCT = 0.90   # https://www.coinbase.com/advanced-vip, first row (0.60 was wrong)
COINBASE_STABLE_PCT = 0.01  # https://help.coinbase.com/en/exchange/trading-and-funding/exchange-fees says 0.0045 for stable pairs; others report up to 0.01

SOURCES = {
    "coinbase": "https://www.coinbase.com/advanced-vip (seen through a search result, 2026-12-28)",
    "gemini": "https://www.gemini.com/fees/activetrader-fee-schedule",
    "kraken": "https://www.kraken.com/pro/fees",
    "mexc": "https://api.mexc.com/api/v3/exchangeInfo (takerCommission of each market)",
    "gate": "https://api.gateio.ws/api/v4/spot/currency_pairs (fee of each market)",
    "bitget": "https://api.bitget.com/api/v2/spot/public/symbols (takerFeeRate of each market)",
    "whitebit": "https://whitebit.com/api/v4/public/markets (takerFee of each market)",
    "bitso": "https://api.bitso.com/v3/available_books/",
    "foxbit": "https://api.foxbit.com.br/rest/v3/markets",
    "mercado bitcoin": "https://www.mercadobitcoin.com.br/comissoes-prazos-limites",
    "valr": "https://support.valr.com/hc/en-us/articles/360015777451",
    "buda": "https://www.buda.com/api/v2/markets",
}
NOT_INCLUDED = {"coins.ph": "Coins.ph charges a trading fee we have not been able to read"}
CRIPTOYA_QUOTED_USDT = 100   # the size every CriptoYa price is asked for
CRIPTOYA_MAX_USDT = 1000     # beyond this a price asked for 100 says nothing


def kraken_fee_pct(base: str, quote: str, fiats=frozenset(HOME) | {"GBP", "CAD", "AUD", "CHF", "JPY"}) -> float:
    return KRAKEN_STABLE_PCT if base in STABLE_BASES or (base in fiats and quote in fiats) else KRAKEN_CRYPTO_PCT


def _is_criptoya(via: str) -> bool:
    return via.startswith("CriptoYa ") or via.endswith(" (CriptoYa)")


def fee_status(via: str) -> tuple[str, str]:
    """(status, plain sentence or source)"""
    key = venue_key(via)
    if key in NOT_INCLUDED:
        return "not_included", NOT_INCLUDED[key]
    if _is_criptoya(via):
        return "unverified", "CriptoYa says its price already includes the venue's fee"
    if key in SOURCES:
        return "included", SOURCES[key]
    return "unverified", "Fee from our own table, not confirmed at the venue's page"


def step_terms(via: str, from_currency: str, to_currency: str, kind: str) -> dict:
    """The additive fields of one step in the API."""
    status, note = fee_status(via)
    out = {"fee_status": status, "fee_note": note, "quoted_for": None, "access": None}
    if _is_criptoya(via):
        out["quoted_for"] = {"amount": CRIPTOYA_QUOTED_USDT, "currency": "USDT"}
    if kind == "crypto":
        fiat = next((c for c in (from_currency, to_currency) if c in HOME), None)
        if fiat:
            out["access"] = access(via, fiat, HOME[fiat])[0]
    return out


def route_terms(steps, kind: str, is_fiat) -> dict:
    """What a route's money and minutes leave out. Transfer services price and time the whole trip."""
    if kind != "crypto" or not steps:
        return {"fees_not_included": [], "time_not_included": []}
    first, last = is_fiat(steps[0].from_currency), is_fiat(steps[-1].to_currency)
    ends = (["bank_deposit"] if first else []) + (["bank_withdrawal"] if last else [])
    fees = ends + (["network_transfer"] if len(steps) > 1 else [])
    if any(fee_status(s.via)[0] == "not_included" for s in steps):
        fees.append("trading_fee")
    return {"fees_not_included": fees, "time_not_included": ends}
