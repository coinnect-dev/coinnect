"""What koa-break found on 2026-12-28 (attacks/coinnect.py), one test per finding."""
import asyncio
import math
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from coinnect import freshness, main, sanity, source_health
from coinnect.routing.engine import Edge


def E(a, b, via, rate, fee=0.0, minutes=10, **k):
    return Edge(a, b, via, fee, minutes, exchange_rate=rate, **k)


# ── sources that fail ────────────────────────────────────────────────────────

def test_impossible_prices_go_out_with_or_without_a_reference():
    bad = [E("BTC", "USD", "Kraken", r) for r in (math.nan, math.inf, 0.0, -5.0, None)] + [E("BTC", "USD", "Gemini", 6e4, math.nan)]
    good = E("BTC", "USD", "Coinbase", 6e4)
    for usd in ({}, {"USD": 1.0}):
        kept, dropped = sanity.filter_insane(bad + [good], usd)
        assert kept == [good] and sum(dropped.values()) == 6


def test_a_coin_price_a_thousand_times_off_goes_out():
    usd = {"USD": 1.0, "BRL": 5.0}
    good = [E("BTC", "USD", "Kraken", 60000.0), E("BTC", "USDT", "Gemini", 60100.0), E("BRL", "BTC", "Foxbit (BR)", 1 / 300000), E("USD", "BTC", "Kraken", 1 / 60000)]
    bad = [E("BTC", "USD", "Uphold", 6e7), E("BRL", "BTC", "Uphold", 1 / 300)]
    kept, dropped = sanity.filter_insane(good + bad, usd)
    assert kept == good and dropped == {"Uphold": 2}
    assert len(sanity.filter_insane(good[:1] + bad[:1], usd)[0]) == 2      # two venues: nobody knows who is wrong


def test_one_broken_source_does_not_stop_the_others(monkeypatch):
    monkeypatch.setattr(source_health.Cycle, "_save", staticmethod(lambda *a, **k: None))
    c = source_health.Cycle()

    async def boom():
        raise RuntimeError("down")
    assert asyncio.run(c.watch("X", boom())) == [] and c.outcomes["X"] == "error:RuntimeError"


def test_the_exchange_group_failing_leaves_the_rest():
    async def boom():
        raise RuntimeError("down")
    assert asyncio.run(main._or_empty(boom())) == []


def test_a_cached_answer_dies_an_hour_after_its_life():
    c = source_health.Cycle()

    async def cached():
        return ["edge"]
    now = time.monotonic()
    assert asyncio.run(c.watch("X", cached(), {"ts": now - 600}, 300)) == ["edge"]
    assert asyncio.run(c.watch("X", cached(), {"ts": now - 300 - 3700}, 300)) == []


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
    monkeypatch.setattr("coinnect.api.admin_routes._get_client_ip", lambda r: r.headers.get("x-t", "127.0.0.1"))
    for d in ("_contributor_timestamps", "_verify_timestamps"):
        getattr(__import__("coinnect.api.routes", fromlist=["x"]), d).clear()
    monkeypatch.setattr(main, "_edges_store", {"edges": [E("USD", "USDC", "Kraken", 1.0, 0.2), E("USDC", "MXN", "Binance", 20.0, 0.1)], "ts": time.monotonic()})
    return TestClient(main.app), tmp_path / "t.db"


def test_fresh_rates_are_not_stale(api):
    q = api[0].get("/v1/quote?from=USD&to=MXN&amount=500").json()
    assert q["stale"] is False and q["rates_age_seconds"] < 60


def test_old_rates_are_not_called_current(api, monkeypatch):
    monkeypatch.setattr(main, "_edges_store", main._edges_store | {"ts": time.monotonic() - freshness.STALE_AFTER_S - 300})
    q = api[0].get("/v1/quote?from=USD&to=MXN&amount=501").json()
    assert q["stale"] is True and "minutes old" in q["routes"][0]["state_note"]


@pytest.mark.parametrize("amount", ["inf", "nan", "1e400", "1e308", "-1"])
def test_an_amount_that_is_not_an_amount_is_422(api, amount):
    assert api[0].get(f"/v1/quote?from=USD&to=MXN&amount={amount}").status_code == 422


def test_same_currency_is_400_and_open_data_index_answers(api):
    assert api[0].get("/v1/quote?from=USD&to=usd&amount=5").status_code == 400
    assert api[0].get("/v1/snapshot/meta").status_code == 200
    assert api[0].get("/v1/snapshot/" + "9" * 23).status_code == 404 and api[0].get("/rates/" + "9" * 23).status_code == 404


def test_reports_and_signups_are_bounded(api):
    c, _ = api
    raw = '{"from_currency":"USD","to_currency":"MXN","provider":"Wise","rate":%s}'
    for bad in ("NaN", "Infinity"):
        assert c.post("/v1/verify", content=raw % bad, headers={"content-type": "application/json"}).status_code == 422
    assert c.post("/v1/contributors", json={"name": "x" * 5000}).status_code == 422
    assert c.post("/v1/suggestions", json={"name": "x", "note": "y" * 5000, "fingerprint": "abcd"}).status_code == 422
    assert [c.post("/v1/contributors", json={"name": "a"}).status_code for _ in range(7)].count(200) == 5
    assert c.post("/v1/suggestions/999/upvote", json={"fingerprint": "abcd"}).status_code == 404


def test_a_reward_needs_its_own_report_and_is_given_once(api):
    c, path = api
    with sqlite3.connect(path) as d:
        d.execute("INSERT INTO quests (from_currency,to_currency,provider,reward_usd,status,created_at) VALUES ('USD','MXN','Remitly',0.001,'open','2020-01-01')")
    assert c.post("/v1/quests/1/claim?report_id=77").status_code == 404
    body = {"from_currency": "USD", "to_currency": "MXN", "provider": "Wise", "rate": 19.8}
    other = c.post("/v1/verify", json=body).json()["report_id"]
    assert c.post(f"/v1/quests/1/claim?report_id={other}").status_code == 404
    mine = c.post("/v1/verify", json=body | {"provider": "Remitly"}).json()["report_id"]
    assert [c.post(f"/v1/quests/1/claim?report_id={mine}").status_code for _ in range(2)] == [200, 404]
