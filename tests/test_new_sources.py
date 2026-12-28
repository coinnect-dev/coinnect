"""The three adapters added in the 2026-11-29 source review: parsing, flag off by default, flag on."""
import asyncio

from coinnect.exchanges import new_sources as ns

FRANK = [{"date": "2026-11-27", "base": "USD", "quote": "MXN", "rate": 19.6598}]
MERCADO = [
    {"pair": "USDC-BRL", "buy": "5.55000000", "sell": "5.65000000", "last": "5.5510", "date": 1796004643},
    {"pair": "BAD", "buy": "x"},
]
BOC = {"observations": [{"d": "2026-11-27", "FXUSDCAD": {"v": "1.4247"}}]}


def test_frankfurter_rows_become_reference_edges():
    (e,) = ns.frankfurter_edges_from(FRANK, "BANXICO")
    assert (e.from_currency, e.to_currency, e.via) == ("USD", "MXN", "Banxico FIX (MX)")
    assert e.fee_pct == 0.0 and e.exchange_rate == 19.6598
    assert "reference only" in e.instructions


def test_frankfurter_skips_bad_rates():
    assert ns.frankfurter_edges_from([{"quote": "MXN", "rate": 0}, {"quote": "COP"}], "BANREP") == []


def test_mercado_bitcoin_edges_use_bid_ask_and_skip_garbage():
    edges = ns.mercado_edges_from(MERCADO)
    assert len(edges) == 2
    sell, buy = edges
    assert (sell.from_currency, sell.to_currency, sell.exchange_rate) == ("USDC", "BRL", 5.55)
    assert abs(buy.exchange_rate - 1 / 5.65) < 1e-9
    assert sell.fee_pct > ns.MERCADO_FEE_PCT  # the spread is added to the fee


def test_bank_of_canada_names_the_source():
    (e,) = ns.boc_edges_from(BOC)
    assert e.to_currency == "CAD" and e.exchange_rate == 1.4247
    assert "Source: Bank of Canada" in e.instructions
    assert ns.boc_edges_from({"observations": []}) == []


def test_off_by_default_and_makes_no_request(monkeypatch):
    monkeypatch.delenv("COINNECT_NEW_SOURCES", raising=False)

    def boom(*a, **k):
        raise AssertionError("network used while the flag is off")
    monkeypatch.setattr(ns.httpx, "AsyncClient", boom)
    for fn in (ns.get_frankfurter_central_bank_edges, ns.get_mercado_bitcoin_edges, ns.get_bank_of_canada_edges,
               ns.get_criptoya_regional_edges, ns.get_foxbit_edges, ns.get_coinsph_edges, ns.get_bitso_extra_edges, ns.get_okx_p2p_edges):
        assert asyncio.run(fn()) == []


def test_flag_on_fetches_and_caches(monkeypatch):
    monkeypatch.setenv("COINNECT_NEW_SOURCES", "1")
    for c in ns._cache.values():
        c.update(edges=[], ts=0.0)
    calls = []

    async def fake_get(client, url, params=None):
        calls.append(url)
        return BOC

    class FakeClient:
        def __init__(self, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False

    monkeypatch.setattr(ns.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(ns, "_get", fake_get)
    first = asyncio.run(ns.get_bank_of_canada_edges())
    second = asyncio.run(ns.get_bank_of_canada_edges())
    assert len(first) == 1 and second == first and len(calls) == 1


def test_a_failing_source_keeps_the_last_good_edges(monkeypatch):
    monkeypatch.setenv("COINNECT_NEW_SOURCES", "1")
    ns._cache["boc"].update(edges=ns.boc_edges_from(BOC), ts=0.0)  # expired

    async def fake_get(client, url, params=None):
        raise RuntimeError("down")
    monkeypatch.setattr(ns, "_get", fake_get)
    assert len(asyncio.run(ns.get_bank_of_canada_edges())) == 1


CRIPTOYA = {
    "ripio": {"totalAsk": 19.8756, "totalBid": 19.3735},
    "binancep2p": {"totalAsk": 19.72, "totalBid": 19.56},
    "okexp2p": {"totalAsk": 19.73, "totalBid": 21.5},   # bid 10 % off the median: dropped
    "vitawallet": {"totalAsk": 19.8638, "totalBid": 19.5669},
    "broken": {"totalAsk": "x"},
}


def test_criptoya_picks_best_each_way_and_drops_outliers():
    sell, buy = ns.criptoya_edges_from(CRIPTOYA, "MXN")
    assert (sell.from_currency, sell.to_currency, sell.exchange_rate) == ("USDT", "MXN", 19.5669)
    assert "vitawallet" in sell.via
    assert (buy.from_currency, buy.to_currency) == ("MXN", "USDT")
    assert abs(buy.exchange_rate - 1 / 19.72) < 1e-9 and sell.fee_pct == 0.0


def test_criptoya_needs_two_quotes():
    assert ns.criptoya_edges_from({"a": {"totalAsk": 1, "totalBid": 1}}, "MXN") == []
    assert ns.criptoya_edges_from({}, "MXN") == []


def test_foxbit_keeps_only_listed_usd_books():
    data = {"data": [
        {"market_symbol": "usdtbrl", "best": {"ask": {"price": "5.6300"}, "bid": {"price": "5.6200"}}},
        {"market_symbol": "btcbrl", "best": {"ask": {"price": "3"}, "bid": {"price": "2"}}},
        {"market_symbol": "usdcbrl", "best": {}},
    ]}
    sell, buy = ns.foxbit_edges_from(data)
    assert (sell.from_currency, sell.to_currency, sell.exchange_rate) == ("USDT", "BRL", 5.62)
    assert abs(buy.exchange_rate - 1 / 5.63) < 1e-9 and sell.fee_pct > 0


def test_coinsph_book_ticker():
    sell, buy = ns.coinsph_edges_from({"symbol": "USDTPHP", "bidPrice": "63.81", "askPrice": "63.82"})
    assert (sell.to_currency, sell.exchange_rate) == ("PHP", 63.81)
    assert abs(buy.exchange_rate - 1 / 63.82) < 1e-9
    assert ns.coinsph_edges_from({"symbol": "BTCPHP", "bidPrice": "1", "askPrice": "2"}) == []


def test_bitso_extra_books_skip_btc_and_unlisted_quotes():
    data = {"payload": [
        {"book": "usdt_mxn", "bid": "19.667", "ask": "19.669"},
        {"book": "btc_mxn", "bid": "1", "ask": "2"},
        {"book": "usdt_eur", "bid": "1", "ask": "2"},
        {"book": "usd_ars", "bid": "bad", "ask": "1"},
    ]}
    sell, buy = ns.bitso_extra_edges_from(data)
    assert (sell.from_currency, sell.to_currency) == ("USDT", "MXN") and buy.to_currency == "USDT"


def test_okx_p2p_median_of_best_ads_from_a_real_sample():
    import json
    from pathlib import Path
    fx = json.loads((Path(__file__).parent / "fixtures" / "okx_p2p_ars.json").read_text())
    buy_usdt, sell_usdt = ns.okx_p2p_edges_from(fx["sell"], fx["buy"], "ARS")
    assert (buy_usdt.from_currency, buy_usdt.to_currency) == ("ARS", "USDT")
    assert (sell_usdt.from_currency, sell_usdt.to_currency) == ("USDT", "ARS")
    ask = sorted(float(a["price"]) for a in fx["sell"]["data"]["sell"][:5])[2]
    bid = sorted(float(a["price"]) for a in fx["buy"]["data"]["buy"][:5])[2]
    assert abs(buy_usdt.exchange_rate - 1 / ask) < 1e-12 and sell_usdt.exchange_rate == bid
    assert buy_usdt.via == "OKX P2P (live)" and buy_usdt.fee_pct == 0.0


def test_okx_p2p_empty_or_broken_books_make_no_edges():
    assert ns.okx_p2p_edges_from({}, {}, "VES") == []
    broken = {"data": {"sell": [{"price": "x"}, {}], "buy": []}}
    assert ns.okx_p2p_edges_from(broken, broken, "VES") == []
    one_side = {"data": {"sell": [{"price": "1087.5"}], "buy": []}}
    (e,) = ns.okx_p2p_edges_from(one_side, {}, "VES")
    assert (e.from_currency, e.to_currency) == ("VES", "USDT")
