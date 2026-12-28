"""Companies whose terms do not allow publishing their rates: not fetched, not shown, and said so."""
import json
import asyncio
import re
from datetime import date
from pathlib import Path

import time
import pytest
from fastapi.testclient import TestClient

from coinnect import freshness, removed, source_health
from coinnect import main as m
from coinnect.db import history
from coinnect.exchanges import ccxt_adapter, new_sources, remittance_adapter, wise_adapter, yellowcard_adapter
from coinnect.routing.engine import Edge, build_quote

SRC = Path(m.__file__).parent
client = TestClient(m.app)

NAMES = ["Bitget", "Kraken", "Okx", "OKX P2P (live)", "okexp2p (AR)", "okx (CriptoYa)", "Kucoin", "kucoinp2p (AR)",
         "Htx", "huobip2p (CriptoYa)", "Bybit", "bybitp2p (AR)", "CriptoYa bybitp2p (PEN)", "bitgetp2p (CriptoYa)",
         "Cryptocom", "Crypto.com", "Bitstamp", "CoinDCX", "Buda", "buda (CriptoYa)", "Foxbit (BR)",
         "foxbit (CriptoYa)", "TCMB (TR)", "Open market (IR, TGJU)", "Kraken+Wise"]
KEPT = ["Binance", "binancep2p (AR)", "Bitso", "bitsoalpha (CriptoYa)", "Gate", "Mexc", "Coinbase", "Wise",
        "CriptoYa saldo (MXN)", "Velora DEX (Base)", "WhiteBIT", "Mercado Bitcoin (BR)", "BanRep (CO)"]


def edge(via, a="USDT", b="ARS", rate=1500.0):
    return Edge(from_currency=a, to_currency=b, via=via, fee_pct=0.1, estimated_minutes=5, exchange_rate=rate)


@pytest.mark.parametrize("name", NAMES)
def test_removed_names_are_recognised(name):
    assert removed.is_removed(name)


@pytest.mark.parametrize("name", KEPT)
def test_other_sources_stay(name):
    assert not removed.is_removed(name)


def test_nothing_that_fetches_is_left():
    assert not [n for n in ccxt_adapter.SUPPORTED_EXCHANGES if removed.is_removed(n)]
    code = "\n".join(p.read_text() for p in [SRC / "main.py", *(SRC / "exchanges").glob("*.py")])
    for host in ("buda.com/api", "okx.com/v3", "api.foxbit", "api.coindcx",
                 "tcmb.gov.tr", "tgju.org", "ccxt.kraken", "ccxt.bybit", "ccxt.okx", "ccxt.kucoin", "ccxt.bitget",
                 "ccxt.htx", "ccxt.cryptocom", "ccxt.bitstamp"):
        assert host not in code, host


def test_criptoya_drops_them_before_choosing_the_best():
    rows = {"bybit": {"totalBid": 18.0, "totalAsk": 18.1}, "bitso": {"totalBid": 17.9, "totalAsk": 18.2},
            "okexp2p": {"totalBid": 18.0, "totalAsk": 18.0}, "saldo": {"totalBid": 17.8, "totalAsk": 18.3}}
    assert {e.via for e in new_sources.criptoya_edges_from(rows, "MXN")} == {"CriptoYa bitso (MXN)"}


def test_a_refresh_cannot_bring_them_back(monkeypatch, tmp_path):
    """Any adapter, whatever it returns under a removed name, ends out of the stored edges."""
    async def leaked(force_refresh=False):
        return [edge("Kraken"), edge("okexp2p (AR)"), edge("Binance")]

    async def nothing(*a, **k):
        return []

    from coinnect.exchanges import dex_adapter, direct_api_adapter
    for mod in (direct_api_adapter, new_sources, wise_adapter, yellowcard_adapter, remittance_adapter, dex_adapter):
        for attr in dir(mod):
            if attr.startswith("get_") and attr.endswith("_edges"):
                monkeypatch.setattr(mod, attr, nothing)
    monkeypatch.setattr(ccxt_adapter, "get_all_edges", leaked)
    monkeypatch.setattr(history, "DB_PATH", tmp_path / "h.db")
    monkeypatch.setattr(m, "_record_tracked_corridors", nothing)
    history.init_db()
    freshness.reset()
    asyncio.run(m._refresh_once(force=True))
    assert [e.via for e in m.get_cached_edges()] == ["Binance"]


def test_sources_page_lists_each_company_with_its_terms():
    html = client.get("/sources").text
    assert "No live prices: they don" in html and "<!--removed-rows-->" not in html
    for c in removed.REMOVED:
        assert c["terms_url"] in html.replace("&amp;", "&")
    assert html.count("Our reading of their general terms") == sum(c["basis"] == removed.GENERAL for c in removed.REMOVED)


def test_every_company_is_off_and_no_estimate_is_invented():
    assert {c["mode"] for c in removed.REMOVED} == {removed.OFF}
    assert removed.ESTIMATES == {}
    assert removed.estimate_for("Kraken", "USD", "MXN") is None


def test_estimate_mode_never_lets_a_live_price_back(monkeypatch):
    monkeypatch.setattr(removed, "REMOVED", tuple({**c, "mode": removed.ESTIMATE} for c in removed.REMOVED))
    one = removed.Estimate("Kraken", "USD", "MXN", 19.0, 18.8, 19.2, "test", "2026-12-28")
    monkeypatch.setitem(removed.ESTIMATES, ("Kraken", "USD", "MXN"), one)
    assert removed.estimate_for("Kraken", "USD", "MXN") is one
    assert removed.is_removed("Kraken") and removed.keep_edges([edge("Kraken")]) == []


def test_status_says_removed_apart_from_failed(monkeypatch, tmp_path):
    monkeypatch.setattr(history, "DB_PATH", tmp_path / "h.db")
    history.init_db()
    source_health.record({"Kraken": None, "Binance": None})
    body = client.get("/v1/providers/status").json()
    assert [c["name"] for c in body["removed"]] == [c["name"] for c in removed.REMOVED]
    assert all(c["reason"] and c["terms_url"] for c in body["removed"])
    assert [s["name"] for s in body["sources"] if s["name"] in ("Kraken", "Binance")] == ["Binance"]


def test_saved_history_with_a_removed_company_is_not_served(monkeypatch, tmp_path):
    monkeypatch.setattr(history, "DB_PATH", tmp_path / "h.db")
    history.init_db()
    for via in ("Kraken", "Binance"):
        route = build_quote([edge(via, "USD", "MXN", 19.0 if via == "Binance" else 20.0)], "USD", "MXN", 100).routes
        history._write_snapshot("USD", "MXN", 100 if via == "Binance" else 101, route)
    assert [p["best_via"] for p in history.get_history("USD", "MXN", 60)] == ["Binance"]
    kraken = history.get_snapshot_by_id(1)
    assert kraken["routes"] == [] and kraken["best_via"] is None and kraken["they_receive"] is None
    assert kraken["note"] == history.REMOVED_NOTE
    r = client.get("/rates/1")
    assert r.status_code == 200 and "nothing left to show" in r.text
    assert client.get("/v1/snapshot/1").json()["note"] == history.REMOVED_NOTE
    assert "note" not in client.get("/v1/snapshot/2").json()


def _saved(tmp_path, monkeypatch, *vias):
    """One stored row per best route, with a clean second route behind it."""
    monkeypatch.setattr(history, "DB_PATH", tmp_path / "h.db")
    history.init_db()
    conn = history._connect()
    for via in vias:
        routes = [{"rank": 1, "via": via, "total_cost_pct": 0.1, "they_receive": 2000.0, "total_time_minutes": 5},
                  {"rank": 2, "via": "Binance", "total_cost_pct": 0.5, "they_receive": 1990.0, "total_time_minutes": 5}]
        for _ in range(3):
            conn.execute("INSERT INTO rate_snapshots (captured_at, from_currency, to_currency, amount, best_cost_pct, "
                         "best_time_min, they_receive, best_via, routes_json) VALUES (strftime('%Y-%m-%dT%H:%M:%S','now'),"
                         "'USD','MXN',100,0.1,5,2000,?,?)", (via, json.dumps(routes)))
    conn.commit()
    conn.close()


def test_no_public_history_answer_carries_a_removed_company(monkeypatch, tmp_path):
    bad = ("okx (CriptoYa)", "Gate+okx (CriptoYa)+Luno", "Kraken+Binance", "bybitp2p (AR)")
    _saved(tmp_path, monkeypatch, *bad, "Gate")
    for path in ("/v1/history?from=USD&to=MXN", "/v1/history/providers?from=USD&to=MXN", "/v1/snapshot/daily"):
        text = client.get(path).text.lower()
        assert "gate" in text or "binance" in text, path
        assert not any(w in text for w in ("okx", "kraken", "bybit")), path
    meta = client.get("/v1/snapshot/meta").json()
    assert meta["removed_note"] == history.REMOVED_NOTE and meta["available_days"][0]["rows"] == 3
    one = client.get("/v1/snapshot/1").json()          # best was theirs: the other route stays, not promoted
    assert [r["via"] for r in one["routes"]] == ["Binance"] and one["best_via"] is None and one["note"]
    page = client.get("/rates/1").text
    assert "First route shown" in page and "okx" not in page.lower()
    conn = history._connect()
    assert conn.execute("SELECT COUNT(*) FROM rate_snapshots").fetchone()[0] == 15   # nothing deleted or rewritten
    conn.close()


def test_the_dataset_export_applies_the_same_list(monkeypatch, tmp_path):
    import importlib.util
    _saved(tmp_path, monkeypatch, "okx (CriptoYa)", "Gate")
    spec = importlib.util.spec_from_file_location("upload_hf", Path(__file__).parent.parent / "scripts" / "upload_hf.py")
    hf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hf)
    monkeypatch.setattr(hf, "DB_PATH", tmp_path / "h.db")
    summary, detail = hf.export_day_csv(history.datetime.now(history.UTC).strftime("%Y-%m-%d"))
    assert "okx" not in (summary + detail).lower() and "Gate" in summary
    assert len(summary.strip().splitlines()) == 4


def test_quests_never_name_a_removed_company(monkeypatch, tmp_path):
    from coinnect.db import analytics
    monkeypatch.setattr(analytics, "DB_PATH", tmp_path / "a.db")
    analytics.init_analytics_db()
    with analytics._connect() as conn:
        for name in ("Kraken", "Mukuru"):
            conn.execute("INSERT INTO quests (from_currency, to_currency, provider, reward_usd, status, created_at) "
                         "VALUES ('USD','MXN',?,0.001,'open','2026-12-28')", (name,))
    assert [q["provider"] for q in analytics.get_open_quests()] == ["Mukuru"]


@pytest.mark.parametrize("path", ["/exchange/kraken", "/exchange/buda", "/?way=USD.Kraken.USDT", "/exchanges"])
def test_old_links_do_not_break(path):
    r = client.get(path)
    assert r.status_code == 200
    if path.startswith("/exchange/"):
        assert "No live price" in r.text and "rates on Coinnect</p>" not in r.text
    assert "/exchange/kraken<" not in client.get("/sitemap.xml").text


def test_a_corridor_left_with_nothing_says_so():
    r = build_quote(removed.keep_edges([edge("Kraken", "USD", "MXN", 19.0)]), "USD", "MXN", 500)
    assert r.routes == []


def test_a_saved_snapshot_that_never_had_routes_blames_nobody(monkeypatch, tmp_path):
    monkeypatch.setattr(history, "DB_PATH", tmp_path / "h.db")
    history.init_db()
    conn = history._connect()
    conn.execute("INSERT INTO rate_snapshots (captured_at, from_currency, to_currency, amount, best_cost_pct, best_time_min, "
                 "they_receive, best_via, routes_json) VALUES ('2026-12-01T00:00:00','USD','MXN',1,0,0,0,'Gate','[]')")
    conn.commit()
    conn.close()
    r = client.get("/rates/1")
    assert r.status_code == 200 and "no routes" in r.text and "terms" not in r.text
