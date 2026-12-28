"""Selling to a venue pays its bid, buying from it costs its ask: never the better of the two (2026-12-28)."""
import asyncio
import json

import httpx
import pytest

from coinnect.exchanges import direct_api_adapter as da
from coinnect.exchanges import new_sources as ns

BID, ASK = 100.0, 103.0
BOOK = {"bid": BID, "ask": ASK}


def _p2p(request):
    """Binance names the side after the taker: BUY lists what a buyer pays (the ask)."""
    price = ASK if json.loads(request.content)["tradeType"] == "BUY" else BID
    return {"data": [{"adv": {"price": str(price)}}] * 5}


@pytest.mark.parametrize("fetch,cache,payload,base,quote", [
    (da.get_satoshitango_edges, da._satoshitango_cache, {"data": {"ticker": {"USDT": BOOK}}}, "USDT", "ARS"),
    (da.get_uphold_edges, da._uphold_cache, [{"pair": "USDMXN", "bid": str(BID), "ask": str(ASK)}], "USD", "MXN"),
    (da.get_criptoya_edges, da._criptoya_cache, {"ripio": BOOK}, "USDT", "ARS"),
    (da.get_coinbase_edges, da._coinbase_cache, BOOK, "BTC", "USD"),
    (da.get_gemini_edges, da._gemini_cache, BOOK, "BTC", "USD"),
    (da.get_bitflyer_edges, da._bitflyer_cache, {"best_bid": BID, "best_ask": ASK}, "BTC", "JPY"),
    (da.get_independentreserve_edges, da._independentreserve_cache, {"CurrentHighestBidPrice": BID, "CurrentLowestOfferPrice": ASK}, "BTC", "AUD"),
    (da.get_bitso_edges, da._bitso_cache, {"payload": [{"book": "usdt_mxn", "last": 101, **BOOK}]}, "USDT", "MXN"),
    (da.get_buda_edges, da._buda_cache, {"ticker": {"last_price": ["101", "COP"], "max_bid": [str(BID), "COP"], "min_ask": [str(ASK), "COP"]}}, "USDC", "COP"),
    (da.get_valr_edges, da._valr_cache, [{"currencyPair": "USDTZAR", "lastTradedPrice": "101", "bidPrice": str(BID), "askPrice": str(ASK)}], "USDT", "ZAR"),
    (da.get_coindcx_edges, da._coindcx_cache, [{"market": "USDTINR", "last_price": "101", "bid": str(BID), "ask": str(ASK)}], "USDT", "INR"),
    (da.get_wazirx_edges, da._wazirx_cache, [{"symbol": "usdtinr", "lastPrice": "101", "bidPrice": str(BID), "askPrice": str(ASK)}], "USDT", "INR"),
    (da.get_bithumb_edges, da._bithumb_cache, {"data": {"USDT": {"bids": [{"price": str(BID)}], "asks": [{"price": str(ASK)}]}}}, "USDT", "KRW"),
    (da.get_binance_p2p_edges, da._binance_p2p_cache, _p2p, "USDT", "MXN"),
])
def test_sell_at_bid_and_buy_at_ask(monkeypatch, fetch, cache, payload, base, quote):
    real = httpx.AsyncClient
    answer = payload if callable(payload) else lambda request: payload
    monkeypatch.setattr(da.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=answer(r)))))
    monkeypatch.setitem(cache, "edges", [])
    monkeypatch.setitem(cache, "ts", 0.0)
    _check(asyncio.run(fetch()), base, quote)


@pytest.mark.parametrize("edges,base,quote", [
    (lambda: ns.mercado_edges_from([{"pair": "USDT-BRL", "buy": BID, "sell": ASK}]), "USDT", "BRL"),
    (lambda: ns.foxbit_edges_from({"data": [{"market_symbol": "usdtbrl", "best": {"bid": {"price": BID}, "ask": {"price": ASK}}}]}), "USDT", "BRL"),
    (lambda: ns.coinsph_edges_from({"symbol": "USDTPHP", "bidPrice": BID, "askPrice": ASK}), "USDT", "PHP"),
    (lambda: ns.bitso_extra_edges_from({"payload": [{"book": "usdt_mxn", "bid": BID, "ask": ASK}]}), "USDT", "MXN"),
    (lambda: ns.okx_p2p_edges_from({"data": {"sell": [{"price": ASK}]}}, {"data": {"buy": [{"price": BID}]}}, "ARS"), "USDT", "ARS"),
    (lambda: ns.criptoya_edges_from({n: {"totalBid": BID, "totalAsk": ASK} for n in ("ripio", "saldo")}, "MXN"), "USDT", "MXN"),
    (lambda: da._criptoya_pair_edges("MXN", {"ripio": {"totalBid": BID, "totalAsk": ASK}}), "USDT", "MXN"),
])
def test_sources_with_a_parser_too(edges, base, quote):
    _check(edges(), base, quote)


def _check(edges, base, quote):
    rate = {(e.from_currency, e.to_currency): e.exchange_rate for e in edges}
    assert rate[(base, quote)] == BID
    if (quote, base) in rate:
        assert rate[(quote, base)] == pytest.approx(1 / ASK)      # there and back never earns


@pytest.mark.parametrize("bid,ask", [(None, 103), (100, None), (0, 103), ("x", 103), (103, 100)])
def test_no_price_without_both_sides(bid, ask):
    assert da._two_sided("Bitso", "USDT", "MXN", bid, ask, 0.78, 15, "Bitso") == []
