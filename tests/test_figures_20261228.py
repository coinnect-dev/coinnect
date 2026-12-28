"""The figure and the label a visitor sees: fees, access, limits, one best route (2026-12-28)."""
import asyncio
import gzip
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from coinnect import main, sanity
from coinnect.exchanges import ccxt_adapter, new_sources as ns
from coinnect.exchanges.direct_api_adapter import _criptoya_pair_edges
from coinnect.routing import venue_terms
from coinnect.routing.chains import hop_ok
from coinnect.routing.engine import ROUTING_HUBS, Edge, build_graph, build_public_quote, executable_edges, fits, most_received
from coinnect.routing.fiat_access import access, leg_offered, venue_key


FIXTURE = Path(__file__).parent / "fixtures" / "edges_matrix_20261202.json.gz"


def E(a, b, via, rate, fee=0.0, minutes=10, **k):
    return Edge(a, b, via, fee, minutes, exchange_rate=rate, **k)


def routes(edges, a, b, amount):
    return build_public_quote(edges, a, b, amount)[0].routes


# ── figures ──────────────────────────────────────────────────────────────────

def test_one_cheapest_and_one_fastest():
    # the lowest fee and the most received are different routes: both used to keep "Cheapest"
    r = routes([E("USD", "MXN", "Wise", 19.0, 0.1, 60), E("USD", "MXN", "Revolut", 20.0, 1.0, 30),
                E("USD", "MXN", "Strike", 19.5, 0.5, 5)], "USD", "MXN", 500)
    assert [x.label for x in r] == ["Cheapest", "Fastest", "Option 3"]


def test_cheapest_is_the_best_in_the_data_even_with_a_higher_fee():
    # ten low-fee routes with a poor price used to fill the search before the good one was reached
    bad = [E("BRL", "USDT", f"CriptoYa v{i} (BRL)", 0.10, 0.0) for i in range(10)]
    r = routes(bad + [E("BRL", "USDT", "Foxbit (BR)", 0.18, 0.5), E("USDT", "USD", "Kraken", 1.0, 0.2)], "BRL", "USD", 500)
    assert r[0].steps[0].via == "Foxbit (BR)"


def test_the_search_by_amount_never_builds_a_dex_leg():
    # the swap has by far the best price, and Gemini cannot send USDC to its chain: no route may use it
    edges = [E("USD", "USDC", "Gemini", 1.0), E("USDC", "USDT", "Uniswap DEX (base)", 5.0), E("USDC", "USDT", "Bitstamp", 1.0), E("USDT", "MXN", "Bitso", 20.0)]
    found = most_received(edges, "USD", "MXN", 500)
    assert [[e.via for e in path] for _, _, path in found] == [["Gemini", "Bitstamp", "Bitso"]]
    assert all(hop_ok(path[i - 1] if i else None, e) for _, _, path in found for i, e in enumerate(path))
    assert not any("DEX" in s.via for r in routes(edges, "USD", "MXN", 500) for s in r.steps)


@pytest.mark.parametrize("a,b", [("USD", "MXN"), ("EUR", "MXN"), ("USD", "BRL"), ("BRL", "USD"), ("MXN", "USD"), ("USD", "INR"), ("USD", "BTC")])
def test_cheapest_against_every_possible_route(a, b):
    """The real rates of 2026-12-02: walk every route of up to three steps and compare."""
    edges = [E(f, t, v, r, p, m, min_amount=mn, max_amount=mx) for f, t, v, p, m, r, mn, mx, _ in json.loads(gzip.open(FIXTURE, "rt").read())]
    graph = build_graph([e for e in executable_edges(edges, a, b) if " DEX (" not in e.via and {e.from_currency, e.to_currency} <= ROUTING_HUBS | {a, b}])
    best = 0.0

    def walk(cur, held, path):
        nonlocal best
        for e in graph.get(cur, []):
            if e.via in {x.via for x in path} or e.to_currency in {a, *(x.to_currency for x in path)} or not fits(e, held):
                continue
            got = held * e.exchange_rate * (1 - e.fee_pct / 100)
            if e.to_currency == b:
                best = max(best, got)
            elif len(path) < 2:
                walk(e.to_currency, got, path + [e])
    walk(a, 500, [])
    shown = routes(edges, a, b, 500)
    assert next(r for r in shown if r.label == "Cheapest").they_receive >= best * 0.9999
    if a == "USD":
        assert not {"mexc", "binance", "kucoin", "bybit"} & {venue_key(s.via) for r in shown for s in r.steps[: None if b == "BTC" else -1]}


def test_one_offer_read_twice_is_one_way_to_send():
    r = routes([E("USD", "USDT", "Kraken", 1.0), E("USDT", "MXN", "saldo (CriptoYa)", 20.0), E("USDT", "MXN", "CriptoYa saldo (MXN)", 19.99),
                E("USDT", "MXN", "Binance P2P (live)", 19.9), E("USDT", "MXN", "Binance", 19.8)], "USD", "MXN", 500)
    assert [x.steps[-1].via for x in r] == ["saldo (CriptoYa)", "Binance P2P (live)", "Binance"]


def test_no_route_passes_twice_through_a_currency():
    edges = [E("USD", "USDT", "Kraken", 1.0), E("USDT", "USDC", "Bitstamp", 1.0), E("USDC", "USDT", "Gemini", 1.0), E("USDT", "MXN", "Bitso", 20.0)]
    for r in routes(edges, "USD", "MXN", 500):
        seen = [r.steps[0].from_currency] + [s.to_currency for s in r.steps]
        assert len(set(seen)) == len(seen)


def test_a_step_limit_is_measured_in_its_own_currency():
    edges = [E("COP", "USDT", "Buda", 1 / 4000), E("USDT", "USD", "Kraken", 1.0, max_amount=1000.0)]
    assert routes(edges, "COP", "USD", 2_000_000)            # 500 USDT reach Kraken: fits
    assert not routes(edges, "COP", "USD", 8_000_000)        # 2,000 USDT do not
    assert routes([E("BTC", "USD", "Kraken", 60000.0)], "BTC", "USD", 0.005)   # no stated minimum is not a minimum of 0.01 BTC


# ── what a venue charges and whom it serves ──────────────────────────────────

def _fetch(name, book, taker):
    class X:
        markets = {s: {"taker": taker} for s in book}
        timeout, session = 1000, None
        def __init__(self, *_): pass
        async def fetch_tickers(self): return book
        async def close(self): pass
    return asyncio.run(ccxt_adapter.fetch_edges_from_exchange(name, ccxt_adapter.SUPPORTED_EXCHANGES[name] | {"class": X}))


def test_mexc_charges_the_taker_fee_of_the_market():
    assert {e.fee_pct for e in _fetch("mexc", {"USD/USDT": {"bid": 1.0, "ask": 1.0}}, 0.0008)} == {0.08}
    assert {e.fee_pct for e in _fetch("mexc", {"USD/USDT": {"bid": 1.0, "ask": 1.0}}, None)} == {0.08}   # unknown is not free


def test_kraken_has_two_schedules():
    fee = venue_terms.kraken_fee_pct
    assert {fee(b, q) for b, q in (("USDC", "EUR"), ("USDT", "USD"), ("USDC", "USDT"), ("EUR", "USD"), ("GBP", "USD"))} == {0.20}
    # a coin on either side is the crypto schedule, also when the currency is the base
    assert {fee(b, q) for b, q in (("BTC", "EUR"), ("ETH", "USDT"), ("ETH", "BTC"), ("EUR", "BTC"), ("USD", "ETH"))} == {0.80}
    assert {e.fee_pct for e in _fetch("kraken", {"USDC/EUR": {"bid": 1.0, "ask": 1.0}}, None)} == {0.2}


def test_bitso_foxbit_and_mercado_carry_their_taker_fee():
    b = ns.bitso_extra_edges_from({"payload": [{"book": "usdt_mxn", "bid": "20", "ask": "20"}, {"book": "usdt_ars", "bid": "20", "ask": "20"}]})
    assert [e.fee_pct for e in b] == [0.78, 0.78, 0.6, 0.6]
    f = ns.foxbit_edges_from({"data": [{"market_symbol": "usdtbrl", "best": {"ask": {"price": "5"}, "bid": {"price": "5"}}}]})
    assert {e.fee_pct for e in f} == {0.5}
    assert ns.MERCADO_FEE_PCT == 0.70


@pytest.mark.parametrize("via,key", [("Binance P2P (live)", "binance"), ("binancep2p (CriptoYa)", "binance"), ("CriptoYa bybitp2p (CLP)", "bybit"),
                                     ("okexp2p (CriptoYa)", "okx"), ("Mercado Bitcoin (BR)", "mercado bitcoin"), ("Kraken", "kraken")])
def test_venue_key(via, key):
    assert venue_key(via) == key


def test_a_venue_that_does_not_serve_the_us_is_not_offered_for_usd():
    edges = [E("USD", "USDT", v, 1.0) for v in ("Mexc", "Binance", "Kucoin", "Kraken")] + [E("USDT", "MXN", "Binance", 20.0)]
    assert {r.steps[0].via for r in routes(edges, "USD", "MXN", 500)} == {"Kraken"}
    assert leg_offered("Binance", "USDT", "MXN") and not leg_offered("Binance P2P", "USD", "MXN")


def test_nor_as_a_middle_step_for_a_sender_there():
    edges = [E("USD", "USDC", "Kraken", 1.0), E("USDC", "USDT", "Mexc", 1.1), E("USDC", "USDT", "Bitstamp", 1.0), E("USDT", "MXN", "Binance", 20.0)]
    assert {s.via for r in routes(edges, "USD", "MXN", 500) for s in r.steps} == {"Kraken", "Bitstamp", "Binance"}


def test_nor_as_the_last_step_when_the_sender_there_buys_a_coin():
    edges = [E("USD", "USDC", "Kraken", 1.0), E("USDC", "BTC", "Mexc", 1.1e-5), E("USDC", "BTC", "Bitstamp", 1e-5), E("USD", "BTC", "Binance", 1.2e-5)]
    assert [[s.via for s in r.steps] for r in routes(edges, "USD", "BTC", 500)] == [["Kraken", "Bitstamp"]]
    # paying out the receiver's currency is the receiver's side: Binance serves Mexico
    assert routes([E("USD", "USDC", "Kraken", 1.0), E("USDC", "MXN", "Binance", 20.0)], "USD", "MXN", 500)


def test_unknown_access_is_said_not_guessed():
    assert access("Kraken", "EUR", "ES")[0] == access("Kraken", "EUR", "EU")[0] == "confirmed"
    assert access("Binance", "MXN", "MX")[0] == "confirmed"
    assert access("Okx", "USD", "US") == ("unconfirmed", "")


def test_p2p_price_is_only_used_near_the_size_it_was_asked_for():
    sell, buy = _criptoya_pair_edges("MXN", {"binancep2p": {"totalAsk": 20.0, "totalBid": 19.9}})
    assert sell.max_amount == 1000 and buy.max_amount == 20000
    t = venue_terms.step_terms(sell.via, "USDT", "MXN", "crypto")
    assert t["quoted_for"] == {"amount": 100, "currency": "USDT"} and t["fee_status"] == "unverified"


def test_what_a_route_leaves_out():
    s = lambda a, b, v: SimpleNamespace(from_currency=a, to_currency=b, via=v)
    fiat = {"EUR", "MXN", "PHP"}.__contains__
    r = venue_terms.route_terms([s("EUR", "USDC", "Kraken"), s("USDC", "MXN", "Binance")], "crypto", fiat)
    assert r == {"fees_not_included": ["bank_deposit", "bank_withdrawal", "network_transfer"], "time_not_included": ["bank_deposit", "bank_withdrawal"]}
    assert "trading_fee" in venue_terms.route_terms([s("USDT", "PHP", "Coins.ph (PH)")], "crypto", fiat)["fees_not_included"]
    assert venue_terms.route_terms([s("EUR", "MXN", "Wise")], "transfer", fiat) == {"fees_not_included": [], "time_not_included": []}


# ── the API ──────────────────────────────────────────────────────────────────

@pytest.fixture
def api(tmp_path, monkeypatch):
    from coinnect.db import analytics, history, keys
    for mod in (analytics, history, keys):
        monkeypatch.setattr(mod, "DB_PATH", tmp_path / "t.db")
    history.init_db(); keys.init_keys_db(); analytics.init_analytics_db()

    async def usd(*a):
        return {"USD": 1.0, "MXN": 20.0}
    monkeypatch.setattr(sanity, "reference_usd_rates", usd)
    monkeypatch.setattr("coinnect.api.routes._get_client_ip", lambda r: "127.0.0.1")
    monkeypatch.setattr(main, "_edges_store", {"edges": [E("USD", "USDC", "Kraken", 1.0, 0.2), E("USDC", "MXN", "Binance", 20.0, 0.1), E("USD", "USDT", "Mexc", 1.1)], "ts": time.monotonic()})
    return TestClient(main.app)


def test_the_answer_says_what_it_leaves_out(api):
    q = api.get("/v1/quote?from=USD&to=MXN&amount=500").json()
    r = q["routes"][0]
    assert r["fees_not_included"] == ["bank_deposit", "bank_withdrawal", "network_transfer"] and "bank_deposit" in r["time_not_included"]
    assert [(s["fee_status"], s["access"]) for s in r["steps"]] == [("included", "confirmed"), ("unverified", "confirmed")]
    assert [(n["venue"], n["currency"], n["country"]) for n in q["not_offered"]] == [("mexc", "USD", "US")]   # the only one with a USD price here
