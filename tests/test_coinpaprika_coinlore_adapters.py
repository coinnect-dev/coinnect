"""Parse saved real responses (2026-12-02) of the two source-radar sources."""
import json
from pathlib import Path

from coinnect.exchanges.direct_api_adapter import (
    parse_coinlore_edges, parse_coinpaprika_edges,
)

FIX = Path(__file__).parent / "fixtures"


def test_coinpaprika_sample_parses():
    edges = parse_coinpaprika_edges(json.loads((FIX / "coinpaprika_usdt.json").read_text()))
    assert len(edges) >= 2
    fwd = next(e for e in edges if e.from_currency == "USDT" and e.to_currency == "USD")
    assert 0.9 < fwd.exchange_rate < 1.1 and fwd.via == "Coinpaprika"


def test_coinpaprika_rejects_bad_payload():
    assert parse_coinpaprika_edges({}) == []
    assert parse_coinpaprika_edges({"quotes": {"USD": {"price": 0}}}) == []


def test_coinlore_sample_parses():
    edges = parse_coinlore_edges(json.loads((FIX / "coinlore_eth.json").read_text()))
    assert len(edges) == 2
    fwd = next(e for e in edges if e.from_currency == "ETH")
    assert fwd.to_currency == "USD" and fwd.exchange_rate > 0
    back = next(e for e in edges if e.to_currency == "ETH")
    assert abs(back.exchange_rate * fwd.exchange_rate - 1) < 1e-9


def test_coinlore_rejects_bad_payload():
    assert parse_coinlore_edges({}) == []
    assert parse_coinlore_edges([{"symbol": "ETH", "price_usd": "x"}]) == []


def test_coinlore_ignores_unlisted_symbol():
    assert parse_coinlore_edges([{"symbol": "BTC", "price_usd": "50000"}]) == []


def test_coinpaprika_skips_crypto_and_bool_quotes():
    payload = {"quotes": {"BTC": {"price": 0.00001}, "ETH": {"price": 0.0006}, "MXN": {"price": True}}}
    assert parse_coinpaprika_edges(payload) == []
