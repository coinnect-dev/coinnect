"""The comparison-first home page and /sources, served by the app (approved preview of 30-nov)."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from coinnect import seo_pages
from coinnect.main import app

STATIC = Path(seo_pages.__file__).parent / "static"
client = TestClient(app)


def test_home_is_the_new_shell_without_third_party_trackers():
    html = client.get("/").text
    assert "how much arrives" in html
    assert "/static/site.css" in html and "/static/home.js" in html
    assert "googletagmanager" not in html and "cdn.tailwindcss.com" not in html
    assert 'id="compare"' in html and 'id="method"' in html and 'id="sources"' in html and 'id="api"' in html
    assert html.count("application/ld+json") == 3          # discoverability kept


def test_sources_page_and_sitemap():
    r = client.get("/sources")
    assert r.status_code == 200 and "Every source, and its state" in r.text
    assert 'rel="canonical" href="https://coinnect.bot/sources"' in r.text
    assert "https://coinnect.bot/sources" in client.get("/sitemap.xml").text


def test_every_static_asset_the_pages_load_exists():
    for page in ("home.html", "sources.html"):
        html = (STATIC / page).read_text()
        for ref in re.findall(r'(?:src|href)="/static/([^"?]+)', html):
            assert (STATIC / ref).exists(), (page, ref)


def test_both_languages_have_the_same_keys():
    js = (STATIC / "site.js").read_text()
    en, es = js.split("    es: {", 1)
    keys = lambda block: set(re.findall(r"(?:^|, )([a-z0-9_]+): '", block, re.M | re.S))
    assert keys(en) == keys(es)


def test_html_data_i_keys_exist():
    js = (STATIC / "site.js").read_text()
    for page in ("home.html", "sources.html"):
        for key in re.findall(r'data-(?:i|ih|iph|ia)="([a-z0-9_]+)"', (STATIC / page).read_text()):
            assert f"{key}: '" in js, (page, key)


def test_provider_groups():
    from coinnect import annotate
    assert annotate.provider_group("Kraken", "live") == "exchange"
    assert annotate.provider_group("Western Union", "estimate") == "estimate"
    assert annotate.provider_group("Wise", "live") == "wise"
    assert annotate.provider_group("TRM (CO)", "live") == "central_bank"
    assert annotate.provider_group("ripio (AR)", "live") == "p2p"
    assert annotate.provider_group("Yadio (P2P)", "live") == "p2p"
