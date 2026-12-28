"""Rate alerts (task e86f062a): created only with a proven address, delivered once, never aimed at a private network."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import coinnect.main as m
from coinnect import alerts
from coinnect.api import routes
from coinnect.db import history
from coinnect.routing.engine import Edge

URL = "https://hooks.example.com/in"
BODY = {"from_currency": "usd", "to_currency": "mxn", "amount": 500, "rate": 18.0, "webhook_url": URL}


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setenv("COINNECT_ALERTS", "1")
    routes._alert_timestamps.clear()
    alerts._challenges.clear()
    yield
    routes._alert_timestamps.clear()
    alerts._challenges.clear()


@pytest.fixture
def calls(monkeypatch):
    got = []

    async def call(url, payload):
        got.append(payload)
        return 200, f'{{"challenge": "{payload.get("challenge")}"}}'
    monkeypatch.setattr(alerts, "_call", call)
    return got


def _edges(rate):
    return [Edge(from_currency="USD", to_currency="MXN", via="Wise", fee_pct=0.0, estimated_minutes=5, exchange_rate=rate)]


def _count():
    conn = alerts._db()
    try:
        return conn.execute("SELECT COUNT(*) FROM rate_alert").fetchone()[0]
    finally:
        conn.close()


def test_created_then_delivered_once_then_forgotten(calls):
    r = TestClient(m.app).post("/v1/alerts", json=BODY)
    assert r.status_code == 201, r.text
    assert calls[0]["type"] == "challenge"
    assert asyncio.run(alerts.deliver(_edges(17.0))) == 0
    assert asyncio.run(alerts.deliver(_edges(18.5))) == 1
    assert calls[-1]["type"] == "rate_alert" and calls[-1]["rate"] == 18.5 and calls[-1]["via"] == "Wise"
    assert _count() == 0
    assert asyncio.run(alerts.deliver(_edges(18.5))) == 0


def test_cancel(calls):
    c = TestClient(m.app)
    alert_id = c.post("/v1/alerts", json=BODY).json()["id"]
    assert c.delete(f"/v1/alerts/{alert_id}").status_code == 200
    assert c.delete(f"/v1/alerts/{alert_id}").status_code == 404


def test_an_address_that_does_not_return_the_challenge_is_refused(monkeypatch):
    async def call(url, payload):
        return 200, "ok"
    monkeypatch.setattr(alerts, "_call", call)
    r = TestClient(m.app).post("/v1/alerts", json=BODY)
    assert r.status_code == 400 and "challenge" in r.json()["detail"]
    assert _count() == 0


@pytest.mark.parametrize("url", ["http://example.com/x", "https://example.com:8443/x", "https://u:p@example.com/", "ftp://a", "https://", "nope"])
def test_only_plain_https_addresses(url):
    with pytest.raises(alerts.AlertError):
        alerts._host_of(url)


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.8", "192.168.1.1", "100.64.0.15", "169.254.169.254", "0.0.0.0", "224.0.0.1"])
def test_private_networks_are_never_called(ip):
    with pytest.raises(alerts.AlertError):
        asyncio.run(alerts._call(f"https://{ip}/x", {}))


def test_one_private_answer_among_public_ones_is_enough_to_refuse(monkeypatch):
    async def run():
        async def lookup(*a, **k):
            return [(0, 0, 0, "", ("8.8.8.8", 443)), (0, 0, 0, "", ("10.0.0.1", 443))]
        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup, raising=False)
        await alerts._public_ip("example.com")
    loop = asyncio.SelectorEventLoop()
    try:
        with pytest.raises(alerts.AlertError):
            loop.run_until_complete(run())
    finally:
        loop.close()


def test_failed_calls_stop_after_the_limit_and_old_alerts_end(calls, monkeypatch):
    c = TestClient(m.app)
    c.post("/v1/alerts", json=BODY)

    async def down(url, payload):
        raise OSError("down")
    monkeypatch.setattr(alerts, "_call", down)
    for _ in range(alerts.MAX_FAILURES):
        assert asyncio.run(alerts.deliver(_edges(18.5))) == 0
        assert _count() == 1
    asyncio.run(alerts.deliver(_edges(18.5)))
    assert _count() == 0


def test_expired(calls):
    TestClient(m.app).post("/v1/alerts", json=BODY)
    asyncio.run(alerts.deliver([], now=datetime.now(UTC) + timedelta(days=alerts.KEEP_DAYS + 1)))
    assert _count() == 0


def test_limits(calls, monkeypatch):
    monkeypatch.setattr(alerts, "MAX_CHALLENGES_PER_HOST", 100)
    c = TestClient(m.app)
    assert [c.post("/v1/alerts", json=BODY).status_code for _ in range(6)] == [201] * 5 + [429]
    routes._alert_timestamps.clear()
    monkeypatch.setattr(alerts, "MAX_PER_HOST", 5)
    assert c.post("/v1/alerts", json=BODY).status_code == 400


@pytest.mark.parametrize("change", [{"amount": 0}, {"rate": -1}, {"to_currency": "usd"}, {"from_currency": "<b>"}])
def test_bad_values(calls, change):
    assert TestClient(m.app).post("/v1/alerts", json={**BODY, **change}).status_code in (400, 422)
    assert calls == []


def test_the_page_sends_what_the_api_takes():
    page = TestClient(m.app).get("/alerts?from=USD").text
    for name in BODY:
        assert f"{name}:" in page


def test_many_callers_cannot_flood_one_site_or_many(monkeypatch):
    called = []

    async def call(url, payload):
        called.append(url)
        return 500, ""
    monkeypatch.setattr(alerts, "_call", call)
    c = TestClient(m.app)

    def ask(url):
        routes._alert_timestamps.clear()  # every request comes from a new caller
        assert c.post("/v1/alerts", json={**BODY, "webhook_url": url}).status_code == 400
    for _ in range(10):
        ask(URL)
    assert len(called) == alerts.MAX_CHALLENGES_PER_HOST
    for n in range(alerts.MAX_CHALLENGES + 10):
        ask(f"https://h{n}.example.com/")
    assert len(called) == alerts.MAX_CHALLENGES


def test_off_by_default_nothing_is_called_and_no_table_appears(calls, monkeypatch):
    monkeypatch.delenv("COINNECT_ALERTS")
    c = TestClient(m.app)
    assert c.get("/alerts").status_code == 404
    assert c.post("/v1/alerts", json=BODY).status_code == 404
    assert c.delete("/v1/alerts/x").status_code == 404
    assert asyncio.run(alerts.deliver(_edges(18.5))) == 0
    assert calls == []
    conn = history._connect()
    try:
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'rate_alert'").fetchone() is None
    finally:
        conn.close()
    from coinnect import seo_pages
    assert "/alerts" not in seo_pages._footer_html()
