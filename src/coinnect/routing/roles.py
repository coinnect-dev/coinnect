"""What each source IS: a place where money can be exchanged, or a published rate.

Every name that appears as ``Edge.via`` has exactly one role:

  venue      a place a person can actually transact: exchange, P2P market, bank or app
             transfer service, on/off-ramp. Only venues become steps of a route.
  reference  a published rate nobody can trade at: central banks, price indexes, aggregated
             price feeds, parallel-market surveys. They feed the ``market`` comparison block
             and nothing else.

A name that is in neither list is ``unclassified``. It is treated as NOT executable (fail
closed), logged once, and a test fails until somebody classifies it, so a new adapter cannot
leak into routes by being forgotten (that is how BCCh, Banxico FIX and Coinpaprika leaked).
"""
from __future__ import annotations

import logging

from coinnect.annotate import CENTRAL_BANKS

logger = logging.getLogger(__name__)

VENUE = "venue"
REFERENCE = "reference"
UNCLASSIFIED = "unclassified"

# Price indexes and rate feeds: nobody can transact at these.
INDEX_FEEDS = frozenset({
    "Market rate", "ECB (reference)", "FloatRates", "x-rates.com (mid-market)",
    "Yadio (P2P)", "CoinGecko (market)", "Coinpaprika", "CoinLore", "CryptoCompare",
    "Frankfurter", "Frankfurter (central banks)", "CurrencyAPI",
    "Blue market (AR)", "Dolar Blue (AR)", "MEP (AR)", "CCL (AR)", "Official (AR)", "Parallel (LB)",
})

# Central banks not in annotate.CENTRAL_BANKS (older spellings kept so they stay reference).
EXTRA_CENTRAL_BANKS = frozenset({"Banxico (MX)"})

# Coins pegged to a fiat currency: exchanges price their markets as currency pairs, not as crypto.
STABLE_BASES = frozenset({"USDT", "USDC", "DAI", "USDG", "PYUSD", "EURC", "EURT", "TUSD", "USDP", "FDUSD"})

REFERENCE_NAMES = INDEX_FEEDS | CENTRAL_BANKS | EXTRA_CENTRAL_BANKS

# CriptoYa re-publishes a venue's own quote. The Argentine ones ("x (AR)") were always
# kept out of routes; the others are the venue itself (its P2P or order book) and stay.
REFERENCE_SUFFIXES = (" (AR)",)

# Real venues that do not follow a naming pattern.
VENUE_NAMES = frozenset({
    # exchanges and order books
    "Binance", "Bitget", "Bithumb", "Bitso", "Bitso (extra books)", "Bitstamp", "Bitvavo", "Btcturk",
    "Buda", "CoinDCX", "Coinbase", "Coins.ph (PH)", "Cryptocom", "Foxbit (BR)", "Gate", "Gemini",
    "Htx", "IndependentReserve", "Indodax", "Kraken", "Kucoin", "Luno", "Mercado Bitcoin (BR)", "Mexc",
    "Okx", "SatoshiTango", "Uphold", "VALR", "WazirX", "bitFlyer",
    # P2P markets
    "Binance P2P", "Binance P2P (live)",
    # remittance, bank and app transfer services
    "Wise", "Yellow Card", "Atlantic Money", "CurrencyFair", "Global66", "Intermex", "Mama Money",
    "MoneyGram", "Mukuru", "Nala", "OFX", "PayPal", "Payoneer", "Paysend", "Remitly", "Revolut", "Ria",
    "Sendwave", "Skrill", "Strike", "Taptap Send", "TransferGo", "Western Union", "WorldRemit", "XE",
    "Xoom", "Zinli",
})
# CriptoYa feeds named "CriptoYa <exchange> (<FIAT>)" and "<exchange> (CriptoYa)": the venue's own book.
VENUE_PREFIXES = ("CriptoYa ",)
VENUE_SUFFIXES = (" (CriptoYa)",)
VENUE_CONTAINS = (" DEX (",)  # on-chain swap venues: "Velora DEX (Base)"


def role_of(via: str) -> str:
    if via in REFERENCE_NAMES or via.endswith(REFERENCE_SUFFIXES):
        return REFERENCE
    if via in VENUE_NAMES or via.startswith(VENUE_PREFIXES) or via.endswith(VENUE_SUFFIXES) or any(m in via for m in VENUE_CONTAINS):
        return VENUE
    return UNCLASSIFIED


_warned: set[str] = set()


def is_executable(via: str) -> bool:
    """True only for venues. Unclassified sources fail closed, with one warning each."""
    role = role_of(via)
    if role == UNCLASSIFIED and via not in _warned:
        _warned.add(via)
        logger.warning("source %r has no role in routing/roles.py: kept out of routes", via)
    return role == VENUE


def validate_edges(edges) -> dict[str, list[str]]:
    """{role: sorted names} for the sources present in ``edges`` (used at refresh and by tests)."""
    out: dict[str, set[str]] = {VENUE: set(), REFERENCE: set(), UNCLASSIFIED: set()}
    for via in {e.via for e in edges}:
        out[role_of(via)].add(via)
    return {k: sorted(v) for k, v in out.items()}
