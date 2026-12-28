"""Past the free quota the answer is 402 with a machine-readable body (no payment rail live), never a bare 429."""
import pytest
from fastapi.testclient import TestClient

from coinnect.db import keys
from coinnect.main import app

TOOL = {"user-agent": "python-requests/2.31", "x-forwarded-for": "203.0.113.77"}


@pytest.fixture(autouse=True)
def fresh_counters():
    for d in (keys._ip_day, keys._ip_hour, keys._fp_day, keys._fp_hour):
        d.clear()
    keys._fp_global_hour = 0
    keys._day_str = keys._now_day(); keys._hour_str = keys._now_hour()
    yield


def test_anonymous_quota_ends_in_402_with_the_way_out(monkeypatch):
    monkeypatch.setattr("coinnect.api.routes._get_client_ip", lambda request: "203.0.113.77")
    c = TestClient(app)
    codes = [c.get("/v1/quote?from=USD&to=MXN&amount=100", headers=TOOL).status_code for _ in range(keys.TIER_LIMITS["anonymous"]["hour"] + 2)]
    assert 402 in codes and 429 not in codes
    r = c.get("/v1/quote?from=USD&to=MXN&amount=100", headers=TOOL)
    assert r.status_code == 402
    b = r.json()
    assert b["error"] == "payment_required" and b["payment"]["status"] == "not_charging_yet" and b["payment"]["accepts"] == []
    assert b["free_key"]["url"].endswith("/v1/keys") and b["contact"]
    assert r.headers["x-payment-status"] == "rails-not-live" and "retry-after" in r.headers
