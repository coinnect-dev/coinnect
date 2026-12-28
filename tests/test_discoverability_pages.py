"""/whitepaper and /docs must carry canonical + description + OG (discoverability, rule 31)."""
import json
import re

import pytest

from fastapi.testclient import TestClient

from coinnect.main import WHITEPAPER_JSONLD, app


def test_whitepaper_jsonld_is_valid_techarticle():
    data = json.loads(WHITEPAPER_JSONLD)
    assert data["@type"] == "TechArticle"
    assert data["url"] == "https://coinnect.bot/whitepaper"


def test_whitepaper_has_canonical_og_jsonld():
    pytest.importorskip("markdown")
    html = TestClient(app).get("/whitepaper").text
    assert '<link rel="canonical" href="https://coinnect.bot/whitepaper">' in html
    assert 'property="og:title"' in html
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    assert json.loads(m.group(1))["@type"] == "TechArticle"


def test_docs_has_canonical_and_description():
    r = TestClient(app).get("/docs")
    assert r.status_code == 200
    assert '<link rel="canonical" href="https://coinnect.bot/docs">' in r.text
    assert 'name="description"' in r.text
    assert "swagger-ui" in r.text
