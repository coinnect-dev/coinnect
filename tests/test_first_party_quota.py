import pytest
from fastapi.testclient import TestClient

from coinnect.db import keys
from coinnect.main import app

BROWSER = {"user-agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130", "sec-fetch-site": "same-origin"}
TOOL = {"user-agent": "curl/8.5"}


@pytest.fixture(autouse=True)
def fresh_counters():
    for d in (keys._ip_day, keys._ip_hour, keys._fp_day, keys._fp_hour):
        d.clear()
    keys._fp_global_hour = 0
    keys._day_str = keys._now_day(); keys._hour_str = keys._now_hour()
    yield


def test_first_party_detection():
    assert keys.is_first_party(BROWSER)
    assert keys.is_first_party({"user-agent": "Mozilla/5.0 Safari", "referer": "https://coinnect.bot/sources"})
    assert not keys.is_first_party({"user-agent": "Mozilla/5.0 Safari"})                      # no same-origin sign
    assert not keys.is_first_party({**BROWSER, "user-agent": "python-httpx/0.28"})             # a tool
    assert not keys.is_first_party({"user-agent": "Mozilla/5.0", "referer": "https://evil.example/https://coinnect.bot/"})
    assert not keys.is_first_party({"sec-fetch-site": "same-origin"})                          # no user agent


def test_internal_callers():
    assert keys.is_internal("100.64.0.2") and keys.is_internal("127.0.0.1") and keys.is_internal("10.1.2.3")
    assert not keys.is_internal("203.0.113.9") and not keys.is_internal("not-an-ip")


def test_first_party_has_its_own_bucket_and_does_not_touch_the_anonymous_one():
    ip = "203.0.113.9"
    for _ in range(keys.TIER_LIMITS["anonymous"]["day"]):
        assert keys.check_anonymous(ip)[0]
    assert not keys.check_anonymous(ip)[0]                      # anonymous API quota used up
    for _ in range(50):
        assert keys.check_first_party(ip)[0]                    # the page still works


def test_first_party_is_capped_per_ip_and_globally():
    ip = "203.0.113.9"
    for _ in range(keys.FIRST_PARTY["hour"]):
        assert keys.check_first_party(ip)[0]
    ok, info = keys.check_first_party(ip)
    assert not ok and info["reason"] == "hourly_limit"
    assert keys.check_first_party("203.0.113.10")[0]            # another visitor is unaffected
    keys._fp_global_hour = keys.FIRST_PARTY["global_hour"]
    assert keys.check_first_party("198.51.100.1")[1]["reason"] == "site_busy"


def test_seconds_to_reset():
    assert 1 <= keys.seconds_to_reset("hourly_limit") <= 3600
    assert 1 <= keys.seconds_to_reset("daily_limit") <= 86400


def test_quote_endpoint_end_to_end(monkeypatch):
    c = TestClient(app)
    ip = "203.0.113.50"
    monkeypatch.setattr("coinnect.net.client_ip", lambda r: ip)
    monkeypatch.setattr("coinnect.api.routes._get_client_ip", lambda r: ip)
    for _ in range(keys.TIER_LIMITS["anonymous"]["day"]):
        keys.check_anonymous(ip)
    r = c.get("/v1/quote?from=USD&to=MXN&amount=100", headers=TOOL)            # tool: 402 (3-dec-2026, was 429) with a useful header set
    assert r.status_code == 402 and r.headers["x-ratelimit-reason"] == "daily_limit"
    assert int(r.headers["retry-after"]) > 0 and r.json()["free_key"]["url"].endswith("/v1/keys")
    r = c.get("/v1/quote?from=USD&to=MXN&amount=100", headers=BROWSER)         # the page: not 429 (503 while edges load)
    assert r.status_code not in (402, 429)
    monkeypatch.setattr("coinnect.api.routes._get_client_ip", lambda r: "100.64.0.2")
    assert c.get("/v1/quote?from=USD&to=MXN&amount=100", headers=TOOL).status_code not in (402, 429)   # tailnet: exempt


def test_page_keeps_the_last_answer_on_429():
    from pathlib import Path
    js = (Path(keys.__file__).parent.parent / "static" / "home.js").read_text()
    assert "coinnect_last_" in js and "x-ratelimit-reason" in js and "cachedBox" in js
