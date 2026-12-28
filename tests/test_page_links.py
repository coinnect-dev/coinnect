"""Link and chrome checks for the long-form public pages (/about, /whitepaper, /suggest, /get-listed, /docs).

Offline by default: every internal link must resolve (status 200, anchors must exist) and no link may
point at the dead github.com/koalabs/coinnect or at a relative ROADMAP.md. Set COINNECT_LINKCHECK=1 to
also fetch the external links (network).
"""
import os
import re
from urllib.parse import urldefrag, urljoin, urlparse

import pytest
from fastapi.testclient import TestClient

from coinnect.main import app

pytest.importorskip("markdown")
PAGES = ["/about", "/whitepaper", "/docs", "/suggest", "/get-listed"]
client = TestClient(app)


def _hrefs(html):
    return [h for h in re.findall(r'href="([^"]+)"', html) if not h.startswith(("mailto:", "javascript:", "#"))]


def _html(path):
    r = client.get(path)
    assert r.status_code == 200, path
    return r.text


@pytest.mark.parametrize("page", PAGES)
def test_internal_links_resolve(page):
    base = "https://coinnect.bot" + page
    for h in _hrefs(_html(page)):
        u = urlparse(urljoin(base, h))
        if u.netloc != "coinnect.bot":
            continue
        assert not h.startswith("./"), f"{page}: relative link {h}"
        r = client.get(u.path + (f"?{u.query}" if u.query else ""))
        assert r.status_code == 200, f"{page}: {h} -> {r.status_code}"
        if u.fragment and r.headers.get("content-type", "").startswith("text/html"):
            assert f'id="{u.fragment}"' in r.text, f"{page}: anchor {h} missing"


@pytest.mark.parametrize("page", PAGES)
def test_no_dead_github_or_relative_roadmap(page):
    html = _html(page)
    assert "github.com/koalabs/coinnect" not in html
    assert 'href="./ROADMAP.md"' not in html and 'href="ROADMAP.md"' not in html


def test_about_links_to_real_repo():
    assert 'href="https://github.com/coinnect-dev/coinnect"' in _html("/about")


def test_whitepaper_roadmap_points_at_github_docs():
    assert 'href="https://github.com/coinnect-dev/coinnect/blob/main/docs/ROADMAP.md"' in _html("/whitepaper")
    assert os.path.exists(os.path.join(os.path.dirname(__file__), "..", "docs", "ROADMAP.md"))


@pytest.mark.parametrize("page", ["/about", "/whitepaper"])
def test_language_selector_and_ctas(page):
    html = _html(page)
    assert "/static/i18n.js" in html and "/static/page-chrome.js" in html
    assert 'id="langPicker"' in html and 'id="enNote"' in html
    # CTA: try a quote (home), API key
    assert 'data-i18n="cta_quote"' in html and 'href="/"' in html
    assert 'href="/#api"' in html
    # English body stays left-to-right even when an RTL language is picked
    assert 'dir="ltr"' in html


def test_new_i18n_keys_exist_in_every_language():
    from coinnect import seo_pages
    from pathlib import Path

    static = Path(seo_pages.__file__).parent / "static"
    keys = ["nav_about", "back_app", "cta_quote", "cta_x402", "page_en_only"]
    for f in [static / "i18n.js", *sorted((static / "i18n").glob("*.js"))]:
        txt = f.read_text()
        for k in keys:
            assert f"{k}:" in txt, f"{f.name} missing {k}"
    assert len(list((static / "i18n").glob("*.js"))) == 16


@pytest.mark.skipif(not os.environ.get("COINNECT_LINKCHECK"), reason="network link check; set COINNECT_LINKCHECK=1")
@pytest.mark.parametrize("page", ["/about", "/whitepaper"])
def test_external_links_live(page):
    import httpx

    bad = []
    for h in sorted({h for h in _hrefs(_html(page)) if h.startswith("http") and "coinnect.bot" not in h}):
        try:
            code = httpx.get(h, follow_redirects=True, timeout=15, headers={"User-Agent": "coinnect-linkcheck"}).status_code
        except Exception as e:  # noqa: BLE001
            code = repr(e)
        if code != 200:
            bad.append((h, code))
    assert not bad, bad


def test_every_public_page_counts_its_visits():
    for page in ("/", "/about", "/privacy", "/sources", "/whitepaper"):
        assert _html(page).count("https://stats.ndns.club/script.js") == 1, page
