"""Type tokens: Schibsted Grotesk only, self-hosted; monospace is left for code (reads files only)."""
import re
from pathlib import Path

from coinnect import seo_pages

STATIC = Path(seo_pages.__file__).parent / "static"


def test_type_tokens():
    css = (STATIC / "site.css").read_text()
    assert re.search(r'--font:\s*"Schibsted Grotesk"', css)
    for page in ("home.html", "sources.html", "about.html"):
        assert "/static/fonts/fonts.css" in (STATIC / page).read_text(), page
    for page in ("home.html", "sources.html"):
        assert "Geist.woff2" not in (STATIC / page).read_text(), page
    fonts_css = (STATIC / "fonts" / "fonts.css").read_text()
    urls = re.findall(r"url\(['\"]?(/static/fonts/[^'\")]+\.woff2)", fonts_css)
    assert urls
    for u in urls:
        assert (STATIC / u.removeprefix("/static/")).is_file(), u


def test_no_page_wide_tabular_figures():
    # Schibsted Grotesk's tnum feature also widens the comma, period and colon ("9 , 911"), so it never goes on body.
    from pathlib import Path
    css = (Path(__file__).resolve().parents[1] / "src/coinnect/static/site.css").read_text()
    body = next(line for line in css.splitlines() if line.startswith("body {"))
    assert "tabular-nums" not in body
