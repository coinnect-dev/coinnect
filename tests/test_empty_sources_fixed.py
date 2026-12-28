"""Sources that returned nothing for weeks (task c83b4fd0): Bybit, WhiteBIT and the Turkish central bank answer again."""
import asyncio

import ccxt.async_support as ccxt

from coinnect.exchanges import ccxt_adapter


def test_whitebit_reads_bid_and_ask_from_the_v1_ticker(monkeypatch):
    async def fetch(self, url, *a, **k):
        assert url == "https://whitebit.com/api/v1/public/tickers"
        return {"success": True, "result": {
            "USDT_EUR": {"ticker": {"bid": "0.9359", "ask": "0.9364", "last": "0.936"}, "at": 1798101204},
            "DEAD_USDT": {"ticker": {"bid": "0", "ask": "0", "last": "0"}, "at": 1798101204},
            "BTC_PERP": {"ticker": {"bid": "48000", "ask": "48001", "last": "48000"}, "at": 1798101204}}}
    monkeypatch.setattr(ccxt.whitebit, "fetch", fetch)
    edges = asyncio.run(ccxt_adapter.fetch_edges_from_exchange("whitebit", ccxt_adapter.SUPPORTED_EXCHANGES["whitebit"]))
    assert [(e.from_currency, e.to_currency, e.via) for e in edges] == [
        ("USDT", "EUR", "Whitebit"), ("EUR", "USDT", "Whitebit")]
    assert edges[0].exchange_rate == 0.9359
    assert edges[1].exchange_rate == 1 / 0.9364


