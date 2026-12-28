"""Best option first, one number format, and small crypto amounts never shown as 0."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).parent.parent / "src/coinnect/static"


@pytest.mark.skipif(not shutil.which("node"), reason="node not available")
def test_decimals_follow_the_amount():
    js = (STATIC / "home.js").read_text()
    fn = js[js.index("function adec"):].split("\n")[0]
    out = subprocess.run(["node", "-e", fn + "console.log(JSON.stringify([9771.01, 412.5, 0.00512].map(adec)))"],
                         capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [0, 2, 6]


def test_best_route_is_marked_and_comes_before_the_summary():
    js = (STATIC / "home.js").read_text()
    assert "' best'" in js and 'class="r-cur"' in js
    assert js.index('class="ways"') < js.index('<p class="lead">') < js.rindex("referenceHtml(d)")
    assert "toFixed(1) + '%'" not in js


def test_engine_keeps_precision_for_small_amounts():
    from coinnect.routing.engine import Edge, build_quote
    edges = [Edge("USD", "BTC", "Kraken", fee_pct=0.5, estimated_minutes=10, exchange_rate=0.000017)]
    got = build_quote(edges, "USD", "BTC", 500).routes[0].they_receive
    assert got == pytest.approx(500 * 0.000017 * 0.995, rel=1e-3)


def test_engine_keeps_two_decimals_for_fiat():
    from coinnect.routing.engine import Edge, build_quote
    edges = [Edge("USD", "MXN", "Bitso", fee_pct=0.5, estimated_minutes=10, exchange_rate=19.123456)]
    got = build_quote(edges, "USD", "MXN", 2).routes[0].they_receive
    assert got == round(got, 2)
