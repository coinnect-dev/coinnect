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
    edges = [_edge("MXN", "USD", "Wise", 0.05), _edge("USD", "MXN", "Wise", 19.0), _edge("USD", "MXN", "Coinbase", 19.1)]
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
    assert "Estimate, not a live quote" in seo_pages.generate_exchange_page("wise")
    assert "since the last restart" in seo_pages.generate_exchange_page("mexc")


def _app_and_exchange(monkeypatch, exchange_rate):
    edges = [_edge("USD", "MXN", "Wise", 19.0), _edge("USD", "MXN", "Remitly", 18.8), _edge("USD", "MXN", "Coinbase", exchange_rate)]
    monkeypatch.setattr(m, "get_cached_edges", lambda: edges)
    seo_pages._html_cache.clear()
    freshness.record(edges, {"Remitly"})


@pytest.mark.parametrize("path", ["/send/usd-to-mxn", "/send/us/mx/usd/mxn/300"])
def test_cheapest_once_and_only_with_every_fee(client, monkeypatch, path):
    _app_and_exchange(monkeypatch, 18.5)                       # an app delivers the most: its price is complete
    page = client.get(path).text
    assert page.count(">Cheapest<") == 1 and page.count("before some fees") == 1
    _app_and_exchange(monkeypatch, 19.5)                       # an exchange delivers the most, without bank fees
    page = client.get(path).text
    assert ">Cheapest<" not in page and "The cheapest route is" not in page
    assert "the most arrives via Coinbase, before some fees" in page


def test_country_pages_carry_no_cheapest_label(client, monkeypatch):
    _app_and_exchange(monkeypatch, 18.5)
    page = client.get("/rates/mexico").text
    assert ">Remitly<" in page and ">Cheapest<" not in page and ">Fastest<" not in page


def test_structured_data_cannot_close_its_script_tag():
    import json
    out = seo_pages._ld({"name": "</script><b>"})
    assert "<" not in out and json.loads(out) == {"name": "</script><b>"}


@pytest.mark.parametrize("missing", [[], ["bank_deposit"], ["bank_withdrawal"], ["network_transfer"], ["trading_fee"]])
def test_any_fee_the_engine_leaves_out_takes_the_label_away(client, monkeypatch, missing):
    """The label follows route_terms()["fees_not_included"], whatever the fee, not the kind of route."""
    monkeypatch.setattr(seo_pages, "route_terms", lambda *a: {"fees_not_included": missing, "time_not_included": []})
    _app_and_exchange(monkeypatch, 18.5)
    page = client.get("/send/usd-to-mxn").text
    data = "".join(page.split('<script type="application/ld+json">')[1:])
    assert page.count(">Cheapest<") == (0 if missing else 1)
    assert ("before some fees" in page) == bool(missing) and ("before some fees" in data) == bool(missing)
