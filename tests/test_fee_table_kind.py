"""Wise and Yellow Card are estimates: nothing is read from them."""
from coinnect import annotate, freshness
from coinnect.routing.engine import Edge


def e(via):
    return Edge(from_currency="USD", to_currency="MXN", via=via, fee_pct=0.1,
                estimated_minutes=10, exchange_rate=19.0)


def test_wise_and_yellow_card_are_estimates():
    freshness.reset()
    freshness.record([e("Wise"), e("Yellow Card"), e("Binance"), e("Remitly")], {"Remitly"})
    s = freshness.snapshot()
    kinds = {p["name"]: p["kind"] for p in s["providers"]}
    assert kinds == {"Wise": "estimate", "Yellow Card": "estimate", "Binance": "live", "Remitly": "estimate"}
    assert s["live_fresh"] == 1 and s["estimates"] == 3 and s["fee_tables"] == 0
    freshness.reset()


def test_routes_through_them_are_estimate_state_even_before_a_refresh():
    class S:
        def __init__(self, via):
            self.via, self.instructions = via, ""

    assert annotate.route_state([S("Yellow Card")], {})[0] == "estimate"
    assert annotate.route_state([S("Wise")], {})[0] == "estimate"
    assert annotate.route_class([S("Yellow Card")], {}) == "transfer"
    assert annotate.route_state([S("Binance")], {"Binance": "live"})[0] == "live"
