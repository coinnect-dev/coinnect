"""Sanity guard (ticker collisions) and per-provider freshness."""
from collections import Counter

from coinnect import freshness, sanity
from coinnect.routing.engine import Edge

USD = {"USD": 1.0, "MXN": 19.0, "MNT": 3630.0, "INR": 92.9, "ARS": 1450.0, "EUR": 0.91}


def e(a, b, rate, via="X"):
    return Edge(from_currency=a, to_currency=b, via=via, fee_pct=0.1,
                estimated_minutes=10, exchange_rate=rate)


def test_ticker_collision_is_dropped():
    # HTX lists Mantle as "MNT": USDT->MNT at 2.69 is not Mongolian tugrik.
    kept, dropped = sanity.filter_insane([e("USDT", "MNT", 2.69, "Htx")], USD)
    assert kept == [] and dropped == Counter({"Htx": 1})


def test_inverted_rate_is_dropped():
    assert sanity.verdict(e("USD", "MXN", 1 / 19.0), USD) is False


def test_real_premiums_and_parallel_markets_stay():
    assert sanity.verdict(e("USDT", "INR", 107.1), USD) is True   # Indian USDT premium
    assert sanity.verdict(e("USD", "ARS", 1600.0), USD) is True   # blue dollar
    assert sanity.verdict(e("USD", "MXN", 19.1), USD) is True


def test_crypto_legs_and_unknown_codes_not_judged():
    assert sanity.verdict(e("BTC", "USDT", 90000.0), USD) is None
    assert sanity.verdict(e("USD", "XYZ", 5.0), USD) is None


def test_reference_down_keeps_everything():
    edges = [e("USDT", "MNT", 2.69)]
    kept, dropped = sanity.filter_insane(edges, {})
    assert kept == edges and not dropped


def test_freshness_marks_missing_provider_stale():
    freshness.reset()
    freshness.record([e("USD", "MXN", 19.0, "Bitso"), e("USD", "MXN", 19.1, "Ria")],
                     estimate_vias={"Ria"}, now=1000.0)
    s = freshness.snapshot(now=1010.0)
    rows = {r["name"]: r for r in s["providers"]}
    assert rows["Bitso"]["kind"] == "live" and not rows["Bitso"]["stale"]
    assert rows["Ria"]["kind"] == "estimate"
    assert s["live_fresh"] == 1 and s["estimates"] == 1

    # next refresh: Bitso returns nothing
    freshness.record([e("USD", "MXN", 19.1, "Ria")], estimate_vias={"Ria"}, now=1300.0)
    s = freshness.snapshot(now=1300.0)
    rows = {r["name"]: r for r in s["providers"]}
    assert rows["Bitso"]["stale"] and rows["Bitso"]["edges_now"] == 0
    assert "Bitso" in s["stale_names"] and s["live_fresh"] == 0


def test_coverage_line_has_no_unmeasured_numbers():
    freshness.reset()
    assert "80+" not in freshness.coverage_line()
    freshness.record([e("USD", "MXN", 19.0, "Bitso")], estimate_vias=set(), now=None)
    line = freshness.coverage_line()
    assert line.startswith("1 rate sources answered live")
    freshness.reset()


def test_static_files_have_no_80_plus_claim():
    from pathlib import Path
    static = Path(__file__).resolve().parents[1] / "src" / "coinnect" / "static"
    for name in ("llms.txt", "about.html", ".well-known/agent-card.json"):
        assert "80+" not in (static / name).read_text(), name


# ── New official-rate adapters (parsers only; no network) ──────────────────

def test_bcb_takes_newest_ptax():
    from coinnect.exchanges.direct_api_adapter import _bcb_edges_from
    data = {"value": [
        {"cotacaoVenda": 5.7324, "dataHoraCotacao": "2026-11-16 13:06:32"},
        {"cotacaoVenda": 5.8889, "dataHoraCotacao": "2026-11-20 13:04:00"},
    ]}
    [edge] = _bcb_edges_from(data)
    assert edge.exchange_rate == 5.8889 and "2026-11-20" in edge.instructions
    assert _bcb_edges_from({"value": []}) == []


def test_banguat_soap_parse():
    from coinnect.exchanges.direct_api_adapter import _banguat_edges_from
    xml = ("<VarDolar><fecha>21/11/2026</fecha><referencia>7.64781</referencia></VarDolar>")
    [edge] = _banguat_edges_from(xml)
    assert edge.to_currency == "GTQ" and edge.exchange_rate == 7.64781
    assert _banguat_edges_from("<referencia>764.781</referencia>") == []


def test_bcrp_skips_nd_and_takes_last():
    from coinnect.exchanges.direct_api_adapter import _bcrp_edges_from
    data = {"periods": [{"name": "19.Nov.26", "values": ["3.401"]},
                        {"name": "20.Nov.26", "values": ["n.d."]}]}
    [edge] = _bcrp_edges_from(data)
    assert edge.exchange_rate == 3.401 and "19.Nov.26" in edge.instructions


def test_new_official_rates_are_reference_only():
    from coinnect.routing.engine import is_reference_provider
    assert is_reference_provider("Banguat (GT)") and is_reference_provider("BCRP (PE)")
