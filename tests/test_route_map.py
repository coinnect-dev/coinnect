"""Redesign of 28-dec-2026: the route map and the calculator share one chosen route."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).parent.parent / "src/coinnect/static"
JS = (STATIC / "home.js").read_text()
MAP = (STATIC / "map.js").read_text()
HOME = (STATIC / "home.html").read_text()
node = pytest.mark.skipif(not shutil.which("node"), reason="node not available")


def run(prog: str):
    return json.loads(subprocess.run(["node", "-e", prog], capture_output=True, text=True, check=True).stdout)


def test_map_makes_no_request_and_loads_before_home():
    assert "fetch(" not in MAP and "XMLHttpRequest" not in MAP
    assert HOME.index("map-data.js") < HOME.index("static/map.js") < HOME.index("home.js")
    assert JS.count("/v1/quote?") == 1


def test_every_fiat_currency_of_the_selector_is_on_the_map():
    data = json.loads((STATIC / "map-data.js").read_text().split("window.CoinnectMapData=", 1)[1].rstrip().rstrip(";"))
    block = JS[JS.index("var CUR = ("):JS.index(".split(';')")]
    codes = re.findall(r"[';]([A-Z]{3,4})\|", block)
    assert len(codes) > 55
    missing = [c for c in codes if c not in data["cur"] and c not in ("USDT", "USDC", "BTC", "ETH")]
    assert missing == []
    for c in ("USDT", "USDC", "BTC"):          # digital money is never pinned to a country
        assert c not in data["cur"]


@node
def test_fastest_never_compares_exchanges_with_apps():
    fn = JS[JS.index("  function fastest(list)"):JS.index("  function hopsText")]
    out = run(fn + """
      var a={kind:'transfer',total_time_minutes:60}, b={kind:'transfer',total_time_minutes:30}, c={kind:'crypto',total_time_minutes:15};
      console.log(JSON.stringify([fastest([a,b]).total_time_minutes, fastest([a,b,c])]));""")
    assert out == [30, None]


def test_engine_labels_are_not_shown():
    assert ".label" not in JS and "total_cost_pct" not in JS and "total_cost_pct" not in MAP


def test_exchange_routes_say_what_is_not_counted():
    # the API says what is missing; without the fields every exchange route counts as incomplete
    assert "Array.isArray(r.fees_not_included) ? r.fees_not_included.length > 0 : r.kind === 'crypto'" in JS
    assert "Array.isArray(r.time_not_included) ? r.time_not_included.length > 0 : r.kind === 'crypto'" in JS
    assert "t('time_note')" in JS and JS.count("t('map_fees')") >= 3


def test_choice_works_without_a_pointer():
    assert 'id="fit" tabindex="0"' in HOME and "ArrowRight" in JS and "data-step" in JS
    assert 'id="trip" aria-live="polite"' in HOME and 'id="map" aria-hidden="true"' in HOME


def test_about_page_offers_no_paid_access():
    about = (STATIC / "about.html").read_text()          # nothing is charged today (28-dec-2026)
    assert "x402" not in about and "MPP" not in about and "micropayments" not in HOME


def test_front_knows_every_fee_the_engine_can_leave_out():
    from coinnect.routing.venue_terms import route_terms
    from types import SimpleNamespace as N
    steps = [N(via="Kraken", from_currency="USD", to_currency="USDT"), N(via="Coins.ph", from_currency="USDT", to_currency="PHP")]
    fees = route_terms(steps, "crypto", {"USD", "PHP"}.__contains__)["fees_not_included"]
    assert "trading_fee" in fees and all(f"{f}: 'fee_" in JS for f in fees)


def test_unconfirmed_access_and_one_size_prices_are_said_in_every_language():
    assert "s.access === 'unconfirmed'" in JS and "quoted_for" in JS
    texts = [(STATIC / "site.js").read_text(), *(f.read_text() for f in sorted((STATIC / "i18n/site").glob("*.js")))]
    assert texts[0].count("acc_note:") == 2 and len(texts) == 16
    for txt in texts:
        for key, holes in {"acc_note": ("{venue}",), "q_for": ("{n}", "{cur}"), "miss": ("{list}",), "s_indic": ()}.items():
            found = re.findall(rf"""\b{key}"?: ?(['"])(.*?)\1""", txt)
            assert found and all(h in text for _, text in found for h in holes), (key, txt[:60])


def test_a_corridor_with_an_empty_tab_shows_all():
    """On the crypto tab, going to a corridor with only apps left no route chosen and the page broke."""
    assert "if (!listFor(p).length) st.filter = 'all';" in JS


@node
def test_the_api_order_is_kept_and_badges_sit_on_the_real_maximum_and_minimum():
    """MXN to ARS: the engine may put USDT first when USDT > USDC > USDT gains 0.02 % more. Both orders must work."""
    fn = JS[JS.index("  function pick(routes)"):JS.index("  var FULLSTOP")]
    out = run(fn + """
      var R=function(rank,recv,min,n){return {rank:rank,kind:'crypto',they_receive:recv,total_time_minutes:min,steps:Array(n).fill(0)}};
      var show=function(rs){var l=pick(rs).cr;return [l.map(function(r){return r.they_receive}),badges(l).map(function(b){return [b.r.they_receive].concat(b.keys)}),byAmount(l)]};
      console.log(JSON.stringify([
        show([R(2,1000.2,40,3),R(1,1000,20,2),R(3,990,10,2)]),
        show([R(1,1000.2,40,3),R(2,1000,20,2),R(3,990,10,2)]),
        show([R(1,1000,20,2),R(2,1000.2,40,2)])]));""")
    assert out[0] == [[1000, 1000.2, 990], [[1000, "map_fewer"], [1000.2, "best_flag"], [990, "map_fast"]], False]
    assert out[1] == [[1000.2, 1000, 990], [[1000.2, "best_flag"], [990, "map_fast"]], True]
    assert out[2][1] == [[1000.2, "best_flag"], [1000, "map_fast"]]      # same number of steps: no "Fewer steps"


@node
def test_all_never_hides_one_kind_behind_show_all():
    fn = JS[JS.index("  function firstRows(list)"):JS.index("  function listFor(p)")]
    out = run(fn + """
      var L=function(s){return s.split('').map(function(k,i){return {i:i,kind:k==='c'?'crypto':'transfer'}})}, ids=function(s){return firstRows(L(s)).map(function(r){return r.i})};
      console.log(JSON.stringify([ids('ccccccccta'), ids('tttttttc'), ids('cctccccc'), ids('cccccccc'), ids('ct')]));""")
    assert out == [[0, 1, 2, 3, 4, 8], [0, 1, 2, 3, 4, 7], [0, 1, 2, 3, 4, 5], [0, 1, 2, 3, 4, 5], [0, 1]]
