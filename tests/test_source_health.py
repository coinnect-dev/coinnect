"""Per-source ok/fail counters and their place in /v1/providers/status."""
import asyncio
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from coinnect import source_health
from coinnect.db import history


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "DB_PATH", tmp_path / "history.db")
    source_health._off.clear()
    yield
    source_health._off.clear()


def by_name(rows):
    return {r["name"]: r for r in rows}


async def edges(value):
    return value


def test_seven_day_rate_counts_only_the_window():
    now = datetime(2026, 12, 3, 12, tzinfo=UTC)
    source_health.record({"Buda": "no_rates"}, now - timedelta(days=8))
    source_health.record({"Buda": "no_rates"}, now - timedelta(days=2))
    source_health.record({"Buda": None}, now - timedelta(hours=1))
    source_health.record({"Buda": None}, now - timedelta(hours=1))
    source_health.record({"Buda": None}, now)
    row = by_name(source_health.report(now))["Buda"]
    assert (row["ok_7d"], row["fail_7d"], row["error_rate_7d"], row["status"]) == (3, 1, 0.25, "ok")
    assert row["reason"] == "no_rates"


def test_source_that_never_answers_is_listed_with_its_reason(monkeypatch):
    monkeypatch.delenv("BMX_TOKEN", raising=False)
    cycle = source_health.Cycle()
    asyncio.run(cycle.watch("Banxico (MX)", edges([]), {"edges": [], "ts": 0.0}, 3600, needs="BMX_TOKEN"))
    cycle.save()
    row = by_name(source_health.report())["Banxico (MX)"]
    assert (row["error_rate_7d"], row["status"], row["reason"]) == (1.0, "failing", "not_configured:BMX_TOKEN")


def test_old_answer_served_from_cache_is_a_failure():
    cycle = source_health.Cycle()
    stale = {"edges": [1], "ts": time.monotonic() - 1000}
    asyncio.run(cycle.watch("VALR", edges([1]), stale, 180))
    asyncio.run(cycle.watch("Buda", edges([1]), {"edges": [1], "ts": time.monotonic()}, 180))
    assert cycle.outcomes == {"VALR": "stale_cache", "Buda": None}


def test_raising_adapter_is_counted_without_its_message(caplog):
    async def boom():
        raise ValueError("https://x.test/?token=abc")

    cycle = source_health.Cycle()
    assert asyncio.run(cycle.watch("Wise", boom())) == []  # and the other sources go on
    cycle.save()
    assert "abc" not in caplog.text
    assert by_name(source_health.report())["Wise"]["reason"] == "error:ValueError"


def test_paused_and_switched_off_sources_say_why():
    asyncio.run(source_health.Cycle().watch("DEX quotes", edges([]), flag=("COINNECT_DEX", False)))
    rows = by_name(source_health.report())
    for name in ("Flutterwave", "OFX", "DEX quotes"):
        assert rows[name]["status"] == "paused" and rows[name]["reason"]
        assert rows[name]["error_rate_7d"] is None


def test_a_broken_database_does_not_break_the_refresh(monkeypatch, tmp_path):
    monkeypatch.setattr(history, "DB_PATH", tmp_path)  # a directory, not a file
    cycle = source_health.Cycle()
    cycle.observe("Buda", [1])
    cycle.save()
    assert {r["name"] for r in source_health.report()} == set(source_health.PAUSED)


def test_status_endpoint_lists_sources_even_with_no_edges(monkeypatch):
    import coinnect.main as m
    monkeypatch.setattr(m, "_edges_store", {"edges": [], "ts": 0.0})
    source_health.record({"Banxico (MX)": "not_configured:BMX_TOKEN"})
    body = TestClient(m.app).get("/v1/providers/status").json()
    assert body["providers"] == []
    assert by_name(body["sources"])["Banxico (MX)"]["error_rate_7d"] == 1.0


def test_a_real_refresh_records_every_source(monkeypatch):
    """Network is cut: every adapter must come out counted or paused, none lost."""
    import httpx
    import ccxt.async_support as ccxt
    import coinnect.main as m

    async def down(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.AsyncClient, "send", down)
    monkeypatch.setattr(ccxt.Exchange, "fetch", down)

    async def one_ticker(self, *a, **k):
        return {"BTC/USD": {"bid": 100.0, "ask": 101.0}}
    # one exchange answers: its success must be counted under the name its edges carry
    monkeypatch.setattr(ccxt.kraken, "fetch_tickers", one_ticker)
    monkeypatch.delenv("COINNECT_NEW_SOURCES", raising=False)
    monkeypatch.delenv("COINNECT_DEX", raising=False)
    monkeypatch.setattr(m, "_edges_store", {"edges": [], "ts": 0.0})

    async def nothing(*a):
        return None
    monkeypatch.setattr(m, "_record_tracked_corridors", nothing)
    try:
        asyncio.run(m._refresh_once(force=True))
    finally:
        from coinnect import freshness
        freshness.reset()
    rows = by_name(source_health.report())
    assert (rows["Kraken"]["ok_7d"], rows["Kraken"]["fail_7d"]) == (1, 0)
    for name in ("Bitstamp", "Buda", "Banguat (GT)", "BCRP (PE)", "Banxico (MX)"):
        assert rows[name]["fail_7d"] == 1, name
    assert rows["Foxbit (BR)"]["status"] == "paused"
    for name in ("Flutterwave", "CryptoCompare", "x-rates.com (calculator)"):
        assert rows[name]["status"] == "paused", name
