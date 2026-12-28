"""Task e86f062a: a corridor page per amount, short country addresses, report page, price date on provider pages."""
import pytest
from fastapi.testclient import TestClient

import coinnect.main as m
from coinnect import freshness, seo_pages
from coinnect.routing.engine import Edge


def _edge(frm, to, via, rate):
    return Edge(from_currency=frm, to_currency=to, via=via, fee_pct=0.5, estimated_minutes=10, exchange_rate=rate)


@pytest.fixture
def client(monkeypatch):
    edges = [_edge("MXN", "USD", "Wise", 0.05), _edge("USD", "MXN", "Wise", 19.0), _edge("USD", "MXN", "Bitso", 19.1)]
    monkeypatch.setattr(m, "get_cached_edges", lambda: edges)
    seo_pages._html_cache.clear()
    freshness.reset()
    yield TestClient(m.app)
    seo_pages._html_cache.clear()
    freshness.reset()


def test_the_page_answers_for_the_amount_in_the_address(client):
    r = client.get("/send/mx/us/mxn/usd/1000")
    assert r.status_code == 200
    assert "Best routes for 1000 MXN to USD today" in r.text
    assert '<link rel="canonical" href="https://coinnect.bot/send/mxn-to-usd">' in r.text
    assert 'href="/send/mx/us/mxn/usd/10000"' in r.text  # the usual amount, one click away
    assert "Best routes for 10000 MXN" in client.get("/send/mxn-to-usd").text  # the plain page is unchanged


@pytest.mark.parametrize("path", [
    "/send/mx/us/mxn/usd/0", "/send/mx/us/mxn/usd/-5", "/send/mx/us/mxn/usd/1e9", "/send/mx/us/mxn/usd/nan",
    "/send/mx/us/mxn/usd/99999999999", "/send/mx/us/mxn/mxn/10", "/send/zz/us/mxn/usd/10",
    "/send/mx/us/xxx/usd/10", "/send/mx/us/%3Cscript%3E/usd/10"])
def test_bad_addresses_are_404_and_echo_nothing(client, path):
    r = client.get(path)
    assert r.status_code == 404
    assert "noindex" in r.text and "<script>" not in r.text


def test_big_amounts_are_plain_numbers():
    assert seo_pages.format_amount(5000000) == "5000000"
    assert seo_pages.format_amount(12.5) == "12.50"


def test_the_page_cache_has_a_limit():
    seo_pages._html_cache.clear()
    for i in range(seo_pages.CACHE_MAX_PAGES + 50):
        seo_pages._cache_set(f"k{i}", "x")
    assert len(seo_pages._html_cache) == seo_pages.CACHE_MAX_PAGES
    assert "k0" not in seo_pages._html_cache
    seo_pages._html_cache.clear()


@pytest.mark.parametrize("code,slug", [("mx", "mexico"), ("ar", "argentina"), ("br", "brazil")])
def test_short_country_addresses(client, code, slug):
    r = client.get(f"/{code}", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (301, f"/rates/{slug}")
    assert client.get("/zz").status_code == 404
    assert client.get("/send/mx/us", follow_redirects=False).headers["location"] == "/send/mxn-to-usd"


def test_report_page_posts_what_verify_accepts(client):
    r = client.get("/report")
    assert r.status_code == 200
    for name in ("provider", "from_currency", "to_currency", "rate", "fee_pct"):
        assert f"{name}:" in r.text
    assert 'href="/report"' in client.get("/").text
    assert "/report?from=USD&amp;to=MXN" in client.get("/send/usd-to-mxn").text


def test_provider_page_says_when_and_what_kind(client):
    freshness.record([_edge("USD", "MXN", "Gate", 19), _edge("USD", "MXN", "Ria", 19), _edge("USD", "MXN", "Wise", 19)],
                     {"Ria"}, now=1798100000)
    assert "Last live price: <time datetime=\"2026-12-24T" in seo_pages.generate_exchange_page("gate-io")
    assert "Estimate, not a live quote" in seo_pages.generate_exchange_page("ria-money-transfer")
    assert "a table we keep by hand" in seo_pages.generate_exchange_page("wise")
    assert "since the last restart" in seo_pages.generate_exchange_page("bybit")
