"""Home page respects iOS/Android safe areas (koa-frontier signal mobile-safe-area-insets)."""
from pathlib import Path

from coinnect import seo_pages

STATIC = Path(seo_pages.__file__).parent / "static"
INDEX = (STATIC / "home.html").read_text()
CSS = (STATIC / "site.css").read_text()


def test_viewport_fit_cover():
    assert 'content="width=device-width, initial-scale=1.0, viewport-fit=cover"' in INDEX


def test_safe_area_insets_used_on_edges():
    for edge in ("top", "bottom", "left", "right"):
        assert f"env(safe-area-inset-{edge}" in CSS, edge
    assert "viewport-fit=cover" in (STATIC / "sources.html").read_text()
