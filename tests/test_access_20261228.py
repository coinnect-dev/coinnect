"""Who may be sent where: middle steps, venues of one country, and the first place of a route we could not confirm (2026-12-28)."""
import asyncio

import pytest

from coinnect.exchanges import direct_api_adapter as da
from coinnect.routing import engine
from coinnect.routing.fiat_access import DENIED, LIMITED, REFUSES, access, not_offered, venue_access, venue_key
from coinnect.routing.roles import VENUE_NAMES


def E(f, t, via, rate, fee=0.0, minutes=10):
    return engine.Edge(f, t, via, fee, minutes, exchange_rate=rate)


def routes(edges, a, b, n=500):
    return engine.build_public_quote(edges, a, b, n)[0].routes


def vias(rs):
    return [[s.via for s in r.steps] for r in rs]


def test_the_routes_of_the_home_page_on_28_december():
    """USD to MXN opened with Gate > Btcturk > saldo and Gate > Luno > saldo: none of the three first steps is for a US sender."""
    edges = [E("USD", "ETH", "Gate", 1 / 1540), E("USD", "USDT", "Coinbase", 1.0, 0.6), E("ETH", "USDT", "Btcturk", 1543.0),
             E("ETH", "USDT", "Luno", 1542.0), E("USDT", "MXN", "saldo (CriptoYa)", 20.0)]
    assert vias(routes(edges, "USD", "MXN")) == [["Coinbase", "saldo (CriptoYa)"]]


@pytest.mark.parametrize("via", ["Btcturk", "Luno", "Indodax", "WazirX", "Bithumb", "VALR", "Bitvavo", "bitFlyer", "Mercado Bitcoin (BR)",
                                 "IndependentReserve", "Bitso", "Bitso (extra books)", "Coins.ph (PH)", "SatoshiTango", "Gate", "Mexc", "Binance"])
def test_no_step_of_a_us_sender_uses_it_except_the_payout(via):
    ways = [E("USD", "USDC", "Coinbase", 1.0), E("USDC", "USDT", via, 1.5), E("USDC", "USDT", "Coinbase 2", 1.0), E("USDT", "MXN", "saldo (CriptoYa)", 20.0)]
    assert routes(ways, "USD", "MXN") == []
    assert routes([E("USD", "USDT", via, 1.5), E("USDT", "MXN", "saldo (CriptoYa)", 20.0)], "USD", "MXN") == []


def test_the_payout_belongs_to_the_receiver():
    pay = lambda via, fiat: vias(routes([E("USD", "USDT", "Coinbase", 1.0), E("USDT", fiat, via, 20.0)], "USD", fiat))
    assert pay("Luno", "NGN") and pay("WazirX", "INR") and pay("Bitso", "MXN") and pay("Coins.ph (PH)", "PHP") and pay("VALR", "ZAR")
    assert not pay("Luno", "KES")      # no new sign-ups in Kenya
    assert not pay("WazirX", "BRL")


def test_a_country_venue_serves_its_own_people_on_every_step():
    edges = [E("ZAR", "USDC", "VALR", 0.05), E("USDC", "USDT", "Luno", 1.0), E("USDT", "MXN", "Bitso", 20.0)]
    assert vias(routes(edges, "ZAR", "MXN")) == [["VALR", "Luno", "Bitso"]]
    assert venue_access("Luno", "ZAR") == "confirmed" and venue_access("Luno", "USD") == "denied" and venue_access("Luno", "BTC") == ""


def test_uphold_opens_no_account_in_mexico():
    assert routes([E("USD", "MXN", "Uphold", 20.0)], "USD", "MXN") == []


def _two(unknown_gets):
    return [E("EUR", "USDT", "Mexc", unknown_gets), E("EUR", "USDT", "Bitvavo", 1.0, 0.0, 20), E("USDT", "MXN", "Bitso", 20.0)]


@pytest.mark.parametrize("more,first,label", [(1.009, "Bitvavo", "Sender access confirmed"), (1.011, "Mexc", "Cheapest")])
def test_an_unconfirmed_start_needs_one_percent_more_to_be_first(more, first, label):
    r = routes(_two(more), "EUR", "MXN")
    assert (r[0].steps[0].via, r[0].label) == (first, label)
    assert {x.steps[0].via for x in r} == {"Bitvavo", "Mexc"}
    assert next(x for x in r if x.label == "Cheapest").they_receive == max(x.they_receive for x in r)
    assert [x.rank for x in r] == [1, 2]


def test_an_unconfirmed_middle_step_counts_too():
    edges = [E("EUR", "USDC", "Bitvavo", 1.0), E("USDC", "USDT", "Mexc", 1.0), E("EUR", "BTC", "Bitvavo", 1.0), E("USDT", "MXN", "Bitso", 20.0), E("BTC", "MXN", "Bitso", 19.95)]
    assert vias(routes(edges, "EUR", "MXN")) == [["Bitvavo", "Bitso"], ["Bitvavo", "Mexc", "Bitso"]]
    edges = [E("EUR", "USDC", "Bitvavo", 1.0), E("USDC", "USDT", "Mexc", 1.008), E("EUR", "BTC", "Bitvavo", 1.0), E("USDT", "MXN", "Bitso", 20.0), E("BTC", "MXN", "Bitso", 20.0)]
    assert vias(routes(edges, "EUR", "MXN"))[0] == ["Bitvavo", "Bitso"]


def test_a_transfer_service_is_a_known_start():
    r = routes([E("EUR", "USDT", "Mexc", 1.0), E("USDT", "MXN", "Bitso", 20.0), E("EUR", "MXN", "Wise", 19.9)], "EUR", "MXN")
    assert vias(r)[0] == ["Wise"]


def test_unconfirmed_routes_do_not_take_every_place():
    many = [E("EUR", "USDT", f"x{i} (CriptoYa)", 1.2) for i in range(30)]
    r = routes(many + [E("EUR", "USDT", "Bitvavo", 1.0, 5.0), E("USDT", "MXN", "Bitso", 20.0)], "EUR", "MXN")
    assert ["Bitvavo", "Bitso"] in vias(r)


def test_every_answer_carries_a_source_with_a_date():
    for src in [s for t in DENIED.values() for s in t.values()] + [s for _, s in [*LIMITED.values(), *REFUSES.values()]]:
        assert "2026-" in src and ("https://" in src or "page not recorded" in src), src
    known = {venue_key(v) for v in VENUE_NAMES}
    assert set(LIMITED) | set(REFUSES) <= known
    assert access("Gate", "USD", "US")[0] == "denied"


def test_the_answer_lists_who_was_left_out():
    left = not_offered([E("USD", "BTC", "Gate", 1), E("USD", "MXN", "Uphold", 1), E("USD", "BTC", "Coinbase", 1)], "USD", "MXN")
    assert [(x["venue"], x["currency"]) for x in left] == [("gate", "USD"), ("uphold", "MXN")]


def test_gemini_reads_its_stablecoin_markets_at_their_own_fee(monkeypatch):
    class R:
        def raise_for_status(self): ...
        def json(self): return {"bid": "1", "ask": "1"}

    class C:
        def __init__(self, *a, **k): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *a): ...
        async def get(self, *a, **k): return R()
    monkeypatch.setattr(da.httpx, "AsyncClient", C)
    monkeypatch.setitem(da._gemini_cache, "edges", [])
    fees = {e.to_currency: e.fee_pct for e in asyncio.run(da.get_gemini_edges()) if e.from_currency == "USD"}
    da._gemini_cache["edges"] = []
    assert fees == {"BTC": 1.2, "ETH": 1.2, "USDT": 0.01, "USDC": 0.01}


def test_coinbase_charges_stablecoins_and_coins_differently(monkeypatch):
    class R:
        def raise_for_status(self): ...
        def json(self): return {"bid": "1", "ask": "1"}

    class C:
        def __init__(self, *a, **k): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *a): ...
        async def get(self, *a, **k): return R()
    monkeypatch.setattr(da.httpx, "AsyncClient", C)
    monkeypatch.setitem(da._coinbase_cache, "edges", [])
    fees = {e.to_currency: e.fee_pct for e in asyncio.run(da.get_coinbase_edges()) if e.from_currency == "USD"}
    da._coinbase_cache["edges"] = []
    assert fees == {"BTC": 0.9, "ETH": 0.9, "USDT": 0.01}
