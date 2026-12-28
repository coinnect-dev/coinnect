"""DEX legs: quote parsing from recorded answers, the price-impact cut, and chain-aware hops."""
import gzip
import json
from pathlib import Path

from coinnect.exchanges import dex_adapter as d
from coinnect.routing import chains, roles
from coinnect.routing.engine import Edge, build_public_quote

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / "dex" / f"{name}.json").read_text())


def test_parsers_read_recorded_quotes():
    v = d.parse_velora(load("paraswap_poly"))
    k = d.parse_kyber(load("kyber_poly"))
    j = d.parse_jupiter(load("jup_api"))
    assert round(v["amount_out"], 3) == 1001.016 and v["gas_usd"] > 0
    assert round(k["amount_out"], 3) == 1001.020 and k["gas_usd"] > 0
    assert round(j["amount_out"], 3) == 1001.006 and j["impact_pct"] < 0.001


def test_edge_is_a_venue_with_gas_in_the_cost_and_a_network():
    e = d.edge_from_quotes("Velora", "polygon", "USDC", "USDT", {1000: d.parse_velora(load("paraswap_poly"))})
    assert e.via == "Velora DEX (Polygon)" and e.network == "polygon"
    assert roles.is_executable(e.via) and chains.is_dex(e)
    assert e.fee_pct > 0 and e.fee_pct < 0.01 and "gas" in e.instructions and "Estimate" in e.instructions and "network fees are not included" in e.instructions


def test_price_impact_above_the_limit_drops_that_size():
    good = {"amount_in": 1000.0, "amount_out": 999.0, "impact_pct": 0.05, "gas_usd": 0.01}
    bad = {"amount_in": 10000.0, "amount_out": 9900.0, "impact_pct": 1.0, "gas_usd": 0.01}
    e = d.edge_from_quotes("Velora", "base", "USDC", "USDT", {1000: good, 10000: bad})
    assert e.max_amount == 1000.0
    assert d.edge_from_quotes("Velora", "base", "USDC", "USDT", {1000: bad, 10000: bad}) is None


def test_disabled_by_default(monkeypatch):
    import asyncio
    monkeypatch.delenv("COINNECT_DEX", raising=False)
    assert asyncio.run(d.get_dex_edges()) == []


def _edges():
    rows = json.load(gzip.open(FIX / "edges_matrix_20261202.json.gz", "rt"))
    return [Edge(f, t, v, fee, mins, instructions=ins, exchange_rate=rate, min_amount=mn, max_amount=mx)
            for f, t, v, fee, mins, rate, mn, mx, ins in rows]


def _dex(chain, venue, name, parser):
    return d.edge_from_quotes(venue, chain, "USDC", "USDT", {1000: parser(load(name))})


def test_dex_leg_only_between_venues_that_move_the_token_on_that_chain():
    poly = _dex("polygon", "Velora", "paraswap_poly", d.parse_velora)
    q, _ = build_public_quote(_edges() + [poly], "USD", "MXN", 1000.0)
    with_dex = [r for r in q.routes if any(chains.is_dex(s.via) for s in r.steps)]
    assert with_dex, "Kraken -> DEX -> Bitso on Polygon is a real path"
    for r in with_dex:
        i = [s.via for s in r.steps].index(poly.via)
        assert 0 < i < len(r.steps) - 1
        assert chains.can_withdraw(r.steps[i - 1].via, "USDC", "polygon")
        assert chains.can_deposit(r.steps[i + 1].via, "USDT", "polygon")


def test_no_dex_route_when_neighbours_cannot_use_the_chain():
    base = _dex("base", "Velora", "paraswap_base", d.parse_velora)  # nobody verified takes USDT on Base
    q, _ = build_public_quote(_edges() + [base], "USD", "MXN", 1000.0)
    assert not [r for r in q.routes if any(chains.is_dex(s.via) for s in r.steps)]


def test_dex_is_never_first_or_last():
    assert not chains.hop_ok(None, Edge("USDC", "USDT", "Velora DEX (Polygon)", 0.1, 2, network="polygon"))
    prev = Edge("USD", "USDC", "Kraken", 0.2, 5)
    dexe = Edge("USDC", "USDT", "Velora DEX (Polygon)", 0.1, 2, network="polygon")
    assert chains.hop_ok(prev, dexe)
    assert not chains.hop_ok(dexe, Edge("USDT", "MXN", "Binance", 0.1, 5))   # not verified to take it
    assert chains.hop_ok(dexe, Edge("USDT", "MXN", "Bitso", 0.1, 5))


def test_price_impact_is_not_counted_twice():
    q = {"amount_in": 1000.0, "amount_out": 998.0, "impact_pct": 0.2, "gas_usd": 0.01}
    e = d.edge_from_quotes("Velora", "base", "USDC", "USDT", {1000: q})
    assert round(e.exchange_rate, 4) == 0.998          # impact lives in the rate
    assert e.fee_pct == 0.001                         # the edge fee is gas only
    received = 1000.0 * e.exchange_rate * (1 - e.fee_pct / 100)
    assert round(received, 2) == 997.99


def test_no_dex_route_after_a_full_failure_beyond_an_hour(monkeypatch):
    import asyncio
    monkeypatch.setenv("COINNECT_DEX", "1")
    d._cache.update(edges=[Edge("USDC", "USDT", "Velora DEX (Base)", 0.0, 2, network="base")], ts=-10_000.0)

    class Down:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, *a, **k): raise RuntimeError("down")
    monkeypatch.setattr(d.httpx, "AsyncClient", Down)
    async def nosleep(*_):
        return None
    monkeypatch.setattr(asyncio, "sleep", nosleep)
    assert asyncio.run(d.get_dex_edges()) == []
