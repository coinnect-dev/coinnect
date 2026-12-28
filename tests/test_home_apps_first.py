"""Redesign of 9-dec-2026: the calculator answers first, apps and banks are the default tab,
crypto and P2P live on their own explained tab, names are human, donations moved to /about#support."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
STATIC = ROOT / "src/coinnect/static"
JS = (STATIC / "home.js").read_text()
SITE = (STATIC / "site.js").read_text()
HOME = (STATIC / "home.html").read_text()


def test_default_tab_is_all_then_apps_then_crypto():
    assert "filter: 'all', userTab: false" in JS and "if (!st.userTab) st.filter = 'all';" in JS
    assert JS.index("['all', 'f_all'") < JS.index("['transfer', 'f_transfer'") < JS.index("['crypto', 'f_crypto'")
    assert "/^(transfer|crypto|all)$/.test(q.get('tab')" in JS          # links from before keep working


def test_crypto_tab_is_explained_in_both_languages():
    for k in ("cr_h", "cr_what", "cr_1", "cr_2", "cr_3", "cr_who", "teaser", "ab_h", "ab_local", "ab_p2p", "lim_max"):
        assert SITE.count(f"{k}: '") == 2, k


def test_calculator_is_the_answer():
    assert 'id="amount"' in HOME and 'id="recv"' in HOME and 'id="cxbest"' in HOME
    assert HOME.index('id="qform"') < HOME.index('id="results"')


def test_no_donation_addresses_on_the_home_page():
    assert "0xf0813041" not in HOME and "bc1q" not in HOME
    assert 'href="/about#support"' in HOME
    assert 'id="support"' in (STATIC / "about.html").read_text()


@pytest.mark.skipif(not shutil.which("node"), reason="node not available")
def test_source_ids_read_as_venue_names():
    start = JS.index("  var NAMES = ")
    block = JS[start:JS.index("  function isP2P")]
    prog = block + "console.log(JSON.stringify(['okexp2p (CriptoYa)','saldo (CriptoYa)','Binance P2P (live)','Bitso (extra books)','Velora DEX (Polygon)','Wise'].map(function(v){return venue(v).name})))"
    out = subprocess.run(["node", "-e", prog], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == ["OKX P2P", "Saldo", "Binance P2P", "Bitso", "Velora (Polygon DEX)", "Wise"]


def test_preview_builder_makes_a_relative_noindex_copy(tmp_path):
    data = tmp_path / "data"; data.mkdir()
    (data / "quote-USD-MXN.json").write_text(json.dumps({"amount": 500, "routes": []}))
    (data / "providers-status.json").write_text(json.dumps({"summary": {"live_fresh": 3}}))
    out = tmp_path / "out"
    subprocess.run([sys.executable, str(ROOT / "scripts/build_static_preview.py"), "--data", str(data), "--out", str(out), "--captured", "test"], check=True)
    idx = (out / "index.html").read_text()
    assert 'content="noindex, nofollow"' in idx and "preview-shim.js" in idx and "Preview, not live" in idx
    assert 'src="/static/' not in idx and 'href="/static/' not in idx and "stats.ndns.club" not in idx
    assert "'static/i18n/site/'" in (out / "static/site.js").read_text()
