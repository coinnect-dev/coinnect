"""Sources that returned nothing for weeks (task c83b4fd0): Bybit, WhiteBIT and the Turkish central bank answer again."""
import asyncio
import ssl

import ccxt.async_support as ccxt

from coinnect.exchanges import ccxt_adapter, direct_api_adapter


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


def test_bybit_is_asked_for_spot_not_perpetuals(monkeypatch):
    seen = {}

    async def fetch_tickers(self, *a, **k):
        seen.update(self.options)
        return {"BTC/USDT": {"bid": 100.0, "ask": 101.0}, "BTC/USDT:USDT": {"bid": 100.0, "ask": 101.0}}
    monkeypatch.setattr(ccxt.bybit, "fetch_tickers", fetch_tickers)
    edges = asyncio.run(ccxt_adapter.fetch_edges_from_exchange("bybit", ccxt_adapter.SUPPORTED_EXCHANGES["bybit"]))
    assert seen["defaultType"] == "spot" and seen["fetchMarkets"]["types"] == ["spot"]
    assert [(e.from_currency, e.to_currency) for e in edges] == [("BTC", "USDT"), ("USDT", "BTC")]


def test_tcmb_context_still_verifies_the_chain():
    ctx = direct_api_adapter._tcmb_ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    names = [dict(x[0] for x in c["subject"]).get("commonName") for c in ctx.get_ca_certs()]
    assert "GeoTrust EV RSA CA G2" in names
