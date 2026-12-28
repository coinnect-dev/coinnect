"""The comparison page keeps ways to send and the reference in two separate blocks."""
from pathlib import Path

STATIC = Path(__file__).parent.parent / "src/coinnect/static"


def test_home_renders_two_blocks():
    js = (STATIC / "home.js").read_text()
    assert 'class="ways"' in js and 'class="ref"' in js
    assert js.index('class="ways"') < js.rindex("referenceHtml(d)")
    assert "vs_ref" in js


def test_new_keys_exist_in_en_and_es():
    js = (STATIC / "site.js").read_text()
    for k in ("ways_h", "ref_h", "ref_what", "ref_src", "vs_ref", "vs_ref_above"):
        assert js.count(f"{k}:") >= 2, k
