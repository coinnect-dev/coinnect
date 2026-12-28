"""Which token can enter or leave a venue on which chain, so a DEX leg never invents a route.

A DEX swaps tokens inside the user's own wallet on ONE chain. For a route
``on-ramp -> DEX -> off-ramp`` to be real, the on-ramp must be able to WITHDRAW the token to that
chain and the off-ramp must be able to take a DEPOSIT of the swapped token from it. This table
holds only what a venue's own help pages state (``source``); a venue that is not listed
for a token and chain is treated as unable, so no DEX route is built through it.
"""
from __future__ import annotations

DEX_MARK = " DEX ("


def is_dex(edge_or_via) -> bool:
    via = edge_or_via if isinstance(edge_or_via, str) else edge_or_via.via
    return DEX_MARK in via


# venue name (as in Edge.via, lower case) -> token -> {"withdraw": {...}, "deposit": {...}}; networks lower case.
# Filled from each venue's official network list, see CHAIN_SOURCES.
def _both(*nets: str) -> dict[str, frozenset[str]]:
    return {"withdraw": frozenset(nets), "deposit": frozenset(nets)}


# Read from the venues' own pages on 2026-12-02. Kraken lists networks per asset without splitting
# deposit from withdrawal. Everything not listed here (Binance, Coinbase retail, Bitstamp, OKX...
# could not be read from an official page) is treated as unable: no DEX route goes through it.
CHAIN_SUPPORT: dict[str, dict[str, dict[str, frozenset[str]]]] = {
    "kraken": {"USDC": _both("arbitrum", "base", "polygon", "solana"), "USDT": _both("arbitrum", "polygon", "solana")},
    "bitso": {"USDC": _both("base", "arbitrum", "polygon", "solana"), "USDT": _both("polygon", "solana")},
    "bitso (extra books)": {"USDC": _both("base", "arbitrum", "polygon", "solana"), "USDT": _both("polygon", "solana")},
}
CHAIN_SOURCES: dict[str, str] = {
    "kraken": "https://support.kraken.com/articles/stablecoins-supported-on-kraken",
    "bitso": "https://bitso.com/mx/fees/transactions",
}


def can_withdraw(via: str, token: str, network: str) -> bool:
    return network in CHAIN_SUPPORT.get(via.lower(), {}).get(token, {}).get("withdraw", ())


def can_deposit(via: str, token: str, network: str) -> bool:
    return network in CHAIN_SUPPORT.get(via.lower(), {}).get(token, {}).get("deposit", ())


def hop_ok(prev, nxt) -> bool:
    """May ``nxt`` follow ``prev`` in a route? Only DEX legs are constrained.

    A DEX leg is never first (the sender would need a wallet already holding the token) and never
    chained to another DEX; the leg before it must be able to withdraw the token on its chain, and
    the leg after it must be able to take that token on that chain.
    """
    if nxt is not None and is_dex(nxt):
        if prev is None or is_dex(prev):
            return False
        return can_withdraw(prev.via, nxt.from_currency, nxt.network)
    if prev is not None and is_dex(prev):
        if nxt is None:
            return False
        return can_deposit(nxt.via, prev.to_currency, prev.network)
    return True
