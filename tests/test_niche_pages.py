"""Generated niche pages: title equals the query, ~100-word answer with live numbers, sitemap lists both."""
import re

from coinnect.routing.engine import Edge
from coinnect.seo_pages import NICHE_PAGES, generate_sitemap_xml, render_niche_page


def _edges():
    def e(frm, to, via, rate=1.0):
        return Edge(from_currency=frm, to_currency=to, via=via, fee_pct=0.0, estimated_minutes=0, exchange_rate=rate)
    return [
        e("USD", "ARS", "Blue market (AR)", 1400.0),
        e("USD", "ARS", "Official (AR)", 1000.0),
        e("USD", "MXN", "Wise", 17.0),
        e("USD", "MXN", "Banxico (MX)", 17.5),
    ]


def _answer(html_text):
    return re.search(r'<p class="subtitle">(.*?)</p>', html_text, re.S).group(1)


def test_title_equals_query():
    for slug, query in NICHE_PAGES.items():
        out = render_niche_page(slug, _edges())
        assert f"<title>{query}</title>" in out
        assert f"<h1>{query}</h1>" in out


def test_answer_has_live_numbers_and_about_100_words():
    ars = _answer(render_niche_page("usd-to-ars-blue-rate-api", _edges()))
    assert "1,400.00" in ars and "1,000.00" in ars and "40.0%" in ars
    assert 60 <= len(ars.split()) <= 130
    os_ = _answer(render_niche_page("open-source-money-transfer-comparison", _edges()))
    assert "4 rates" in os_ or "4 " in os_
    assert 60 <= len(os_.split()) <= 130
    assert "estimated" in os_


def test_unknown_slug_is_none():
    assert render_niche_page("nope", _edges()) is None


def test_sitemap_lists_both():
    xml = generate_sitemap_xml()
    for slug in NICHE_PAGES:
        assert f"https://coinnect.bot/{slug}" in xml
