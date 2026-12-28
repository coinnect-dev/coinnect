"""CriptoYa extra pairs: fixture-based, no network."""
import json
from pathlib import Path

import httpx
import pytest

from coinnect.exchanges import direct_api_adapter as d

FIX = json.loads((Path(__file__).parent / "fixtures" / "criptoya_usdt_mxn_100.json").read_text())


def test_edges_per_exchange_per_direction():
    edges = d._criptoya_pair_edges("MXN", FIX)
    ripio = [e for e in edges if e.via == "ripio (CriptoYa)"]
    assert {(e.from_currency, e.to_currency) for e in ripio} == {("USDT", "MXN"), ("MXN", "USDT")}
    sell = next(e for e in ripio if e.from_currency == "USDT")
    buy = next(e for e in ripio if e.from_currency == "MXN")
    assert sell.exchange_rate == FIX["ripio"]["totalBid"]
    assert buy.exchange_rate == pytest.approx(1 / FIX["ripio"]["totalAsk"])


def test_zero_and_outlier_quotes_dropped():
    data = {
        "a": {"totalAsk": 19.7, "totalBid": 19.5},
        "b": {"totalAsk": 19.8, "totalBid": 0},
        "c": {"totalAsk": 19.6, "totalBid": 19.4},
        "d": {"totalAsk": 19.9, "totalBid": 25.0},
    }
    edges = d._criptoya_pair_edges("MXN", data)
    sells = {e.via for e in edges if e.from_currency == "USDT"}
    assert sells == {"a (CriptoYa)", "c (CriptoYa)"}
    assert len([e for e in edges if e.from_currency == "MXN"]) == 4


@pytest.mark.asyncio
async def test_fetch_all_fiats_and_cache(monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json=FIX)

    real = httpx.AsyncClient
    monkeypatch.setattr(d.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    d._criptoya_pairs_cache.update(edges=[], ts=0.0)
    edges = await d.get_criptoya_pairs_edges()
    assert len(calls) == 4 and calls[0].endswith("/api/usdt/mxn/100")
    assert {e.to_currency for e in edges} >= {"MXN", "BRL", "COP", "PEN"}
    await d.get_criptoya_pairs_edges()
    assert len(calls) == 4  # cached
