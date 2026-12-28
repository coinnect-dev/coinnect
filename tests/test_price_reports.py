"""Price check of 28-dec-2026: "Price is right" / "I got a different price" on every open route."""
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from coinnect.api import routes
from coinnect.db import analytics, visits
from coinnect.main import app

ROOT = Path(__file__).parent.parent
STATIC = ROOT / "src/coinnect/static"
SEEN = {"from_currency": "USD", "to_currency": "MXN", "provider": "Kraken > Bitso", "amount": 500, "shown_amount": 9000,
        "route": "USD>Kraken>USDC>Bitso>MXN", "quoted_at": "2026-12-28T16:00:00Z"}
CONFIRM = {**SEEN, "verdict": "confirm"}
DIFFERENT = {**SEEN, "verdict": "different", "received_amount": 8900}


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    monkeypatch.setattr(analytics, "DB_PATH", path)
    monkeypatch.setattr(visits, "SALT_PATH", tmp_path / "visit_salt")
    routes._verify_timestamps.clear()
    analytics.init_analytics_db()
    yield path
    routes._verify_timestamps.clear()


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)       # no lifespan: no refresh, no network


def rows(path):
    conn = sqlite3.connect(path); conn.row_factory = sqlite3.Row
    return [dict(r) for r in conn.execute("SELECT * FROM rate_reports ORDER BY id")]


def test_confirm_is_saved_with_what_was_shown(db, client):
    r = client.post("/v1/verify", json=CONFIRM)
    assert r.status_code == 200 and r.json()["ok"] and r.json()["already"] is False
    (row,) = rows(db)
    assert (row["verdict"], row["shown_amount"], row["amount"], row["reported_rate"]) == ("confirm", 9000, 500, 18)
    assert row["route"] == SEEN["route"] and row["quoted_at"].startswith("2026-12-28T16:00")


def test_one_confirm_per_route_visitor_and_day(db, client):
    client.post("/v1/verify", json=CONFIRM)
    again = client.post("/v1/verify", json={**CONFIRM, "amount": 600, "shown_amount": 10800})
    assert again.status_code == 200 and again.json()["already"] is True and again.json()["report_id"] is None
    client.post("/v1/verify", json={**CONFIRM, "route": "USD>Wise>MXN"})
    client.post("/v1/verify", json=CONFIRM, headers={"user-agent": "another browser"})     # same address: still one
    assert len(rows(db)) == 2


def test_different_price_keeps_what_arrived_and_may_repeat(db, client):
    for _ in range(2):
        assert client.post("/v1/verify", json={**DIFFERENT, "fee_amount": 0, "note": " <b>bank</b>\n\x1b[31m kept 100 \u202e "}).status_code == 200
    a, b = rows(db)
    assert a["received_amount"] == 8900 and a["reported_rate"] == 17.8 and a["fee_amount"] == 0
    assert a["note"] == "<b>bank</b> [31m kept 100"          # stored as written, without control characters


def test_no_ip_and_a_code_that_matches_no_visit(db, client):
    client.post("/v1/verify", json=CONFIRM)
    (row,) = rows(db)
    assert "testclient" not in json.dumps(row) and re.fullmatch(r"[0-9a-f]{16}", row["fingerprint"])
    day = row["ts"][:10]
    assert row["fingerprint"] != visits.visitor_id("testclient", "testclient", day[:7])
    assert row["fingerprint"] == visits.visitor_id("testclient", "", f"rate-report {day}")


@pytest.mark.parametrize("change", [
    {"received_amount": None}, {"received_amount": 0}, {"received_amount": -5}, {"received_amount": 1e13},
    {"amount": 0}, {"amount": None}, {"shown_amount": None}, {"route": None}, {"route": "x" * 401}, {"note": "x" * 281},
    {"fee_amount": -1}, {"fee_amount": 501}, {"verdict": "maybe"}, {"from_currency": "US<D"}, {"provider": " "},
    {"provider": "x" * 101}, {"received_amount": 800}, {"received_amount": 95000}, {"shown_for": 0}, {"quoted_at": "yesterday"},
])
def test_bad_values_are_refused(db, client, change):
    assert client.post("/v1/verify", json={**DIFFERENT, **change}).status_code in (400, 422)
    assert rows(db) == []


@pytest.mark.parametrize("field", ["amount", "shown_amount", "received_amount", "fee_amount", "rate", "fee_pct"])
@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_nan_and_infinity_are_refused_not_a_crash(db, client, field, value):
    body = json.dumps({**DIFFERENT, field: 0}).replace(f'"{field}": 0', f'"{field}": {value}')
    r = client.post("/v1/verify", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 422 and rows(db) == []


def test_a_failed_save_is_an_error_not_a_thank_you(db, client, monkeypatch):
    monkeypatch.setattr(analytics, "DB_PATH", db.parent / "missing" / "history.db")
    r = client.post("/v1/verify", json=CONFIRM)
    assert r.status_code == 503 and "Thanks" not in r.text


def test_the_first_way_to_report_still_works(db, client):
    r = client.post("/v1/verify", json={"from_currency": "usd", "to_currency": "mxn", "provider": "Wise", "rate": 17.5, "fee_pct": 0.6, "amount": 500})
    assert r.status_code == 200 and r.json()["report_id"] == 1
    (row,) = rows(db)
    assert row["verdict"] is None and row["reported_rate"] == 17.5 and row["from_currency"] == "USD"
    for rate in ({}, {"rate": 0}, {"rate": -1}, {"received_amount": 1e12, "amount": 5e-324}):
        assert client.post("/v1/verify", json={"from_currency": "USD", "to_currency": "MXN", "provider": "Wise", **rate}).status_code == 400


def test_ten_reports_an_hour_per_ip(db, client):
    codes = [client.post("/v1/verify", json=DIFFERENT).status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]


def test_a_database_from_before_gets_the_new_columns_and_keeps_its_rows(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE rate_reports (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, from_currency TEXT NOT NULL,
        to_currency TEXT NOT NULL, provider TEXT NOT NULL, reported_rate REAL NOT NULL, reported_fee_pct REAL, amount REAL,
        source TEXT DEFAULT 'web', fingerprint TEXT, api_key_prefix TEXT, verified INTEGER DEFAULT 0, created_at TEXT NOT NULL)""")
    conn.execute("INSERT INTO rate_reports (ts, from_currency, to_currency, provider, reported_rate, created_at) VALUES ('2026-01-01','USD','MXN','Wise',17,'2026-01-01')")
    conn.commit(); conn.close()
    monkeypatch.setattr(analytics, "DB_PATH", path)
    analytics.init_analytics_db(); analytics.init_analytics_db()          # twice: a restart must not fail
    (row,) = rows(path)
    assert row["provider"] == "Wise" and row["verdict"] is None


def test_reports_never_reach_prices_or_order():
    for f in (ROOT / "src/coinnect").rglob("*.py"):
        if f.name not in ("analytics.py", "admin_routes.py", "routes.py"):
            assert "rate_report" not in f.read_text() and "calibration_data" not in f.read_text(), f
    assert "rate_report" not in (ROOT / "src/coinnect/api/admin_routes.py").read_text()
    assert set(re.findall(r"\w*rate_report\w*", (ROOT / "src/coinnect/api/routes.py").read_text())) == {"save_rate_report"}


def test_reading_script_groups_and_neutralises_notes(db, client):
    client.post("/v1/verify", json=CONFIRM)
    client.post("/v1/verify", json={**DIFFERENT, "note": "a | b"})
    before = db.read_bytes()
    out = subprocess.run([sys.executable, str(ROOT / "scripts/price_reports.py"), str(db)], capture_output=True, text=True, check=True).stdout
    assert "### USD to MXN, Kraken > Bitso: 1 right, 1 different, 0 by API" in out and "-1.11%" in out and "a / b" in out
    assert db.read_bytes() == before


def test_privacy_page_says_what_a_report_stores():
    html = (STATIC / "privacy.html").read_text()
    part = html[html.index("Price reports"):]
    for said in ("amount", "fee", "note", "route", "changes every day", "IP address"):
        assert said in part[:1500], said


def test_a_different_amount_sent_is_compared_with_the_quote_it_answers(db, client):
    assert client.post("/v1/verify", json={**DIFFERENT, "amount": 50, "shown_for": 500, "received_amount": 890}).status_code == 200
    (row,) = rows(db)
    assert (row["reported_rate"], row["shown_for"]) == (17.8, 500)


def test_the_page_offers_both_answers_and_never_says_thanks_for_a_failure():
    js = (STATIC / "home.js").read_text()
    assert js.count("pcHtml(r, d)") >= 3                  # defined, in the row and in the map card
    assert "if (bad) { lock(false); err.textContent = t(bad); return; }" in js
    assert re.findall(r"pcCount\('(\w+)'\)", js) == ["price_right", "price_different"] and "window.umami.track(name)" in js
    assert '<b>\' + esc(cur)' in js and "innerHTML = f.note" not in js


KEYS = ("same_cur", "kind_app", "kind_cr", "acc_row", "pc_ok", "pc_diff", "pc_anon", "pc_got", "pc_sent", "pc_fee", "pc_note",
        "pc_send", "pc_cancel", "pc_thanks", "pc_err", "pc_lim", "pc_bad", "pc_far")


def test_every_language_has_the_new_texts():
    site = (STATIC / "site.js").read_text()
    files = sorted((STATIC / "i18n/site").glob("*.js"))
    assert len(files) == 15
    for k in KEYS:
        assert site.count(f" {k}: '") == 2, k
        for f in files:
            assert f.read_text().count(f' "{k}": "') == 1, (f.name, k)


def test_addresses_without_recent_reports_are_forgotten(db, client):
    routes._verify_timestamps.update({f"old{i}": [routes.time.monotonic() - 4000] for i in range(5001)})
    client.post("/v1/verify", json=CONFIRM)
    assert list(routes._verify_timestamps) == ["testclient"]


def test_the_same_currency_twice_never_calls_the_api():
    js = (STATIC / "home.js").read_text()
    load = js[js.index("  async function load()"):]
    assert load.index("st.from === st.to") < load.index("fetch(") and "t('same_cur')" in js
