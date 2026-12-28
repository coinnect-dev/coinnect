"""Umami beacon must be on the static pages and the generated /send, /rates, /exchange pages."""
import re
from pathlib import Path

from coinnect import seo_pages

STATIC = Path(seo_pages.__file__).parent / "static"
TAG = 'src="https://stats.ndns.club/script.js" data-website-id="4c7cc1e2-5850-428f-b8dd-9f2af0b5dba2"'


def test_static_pages_have_tag():
    for name in ("home.html", "sources.html", "about.html", "privacy.html"):
        assert TAG in (STATIC / name).read_text(), name


def test_generated_templates_have_tag():
    src = Path(seo_pages.__file__).read_text()
    heads = len(re.findall(r"\{UMAMI_TAG\}\s*</head>", src))
    assert heads == len(re.findall(r"</head>", src)) >= 4  # every generated page template carries it
    assert TAG in seo_pages.UMAMI_TAG
