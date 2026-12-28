"""The refresh never has more than MAX_CONCURRENT_EXCHANGES exchanges loading markets at once."""
import asyncio

from coinnect.exchanges import ccxt_adapter


def test_exchange_fetches_are_capped(monkeypatch):
    running = {"now": 0, "max": 0}

    async def fake_fetch(name, config):
        running["now"] += 1
        running["max"] = max(running["max"], running["now"])
        await asyncio.sleep(0.01)
        running["now"] -= 1
        return []

    async def fake_bitso():
        return []

    monkeypatch.setattr(ccxt_adapter, "fetch_edges_from_exchange", fake_fetch)
    monkeypatch.setattr(ccxt_adapter, "get_bitso_edges", fake_bitso)
    asyncio.run(ccxt_adapter.get_all_edges(force_refresh=True))
    assert len(ccxt_adapter.SUPPORTED_EXCHANGES) > ccxt_adapter.MAX_CONCURRENT_EXCHANGES
    assert running["max"] == ccxt_adapter.MAX_CONCURRENT_EXCHANGES
