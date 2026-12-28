"""Wise and Yellow Card are hand-kept fee tables, not live sources."""
from coinnect import annotate, freshness
from coinnect.routing.engine import Edge


def e(via):
    return Edge(from_currency="USD", to_currency="MXN", via=via, fee_pct=0.1,
                estimated_minutes=10, exchange_rate=19.0)


def test_wise_and_yellow_card_are_fee_table():
    freshness.reset()
    freshness.record([e("Wise"), e("Yellow Card"), e("Binance"), e("Remitly")], {"Remitly"})
    s = freshness.snapshot()
    kinds = {p["name"]: p["kind"] for p in s["providers"]}
    assert kinds == {"Wise": "fee_table", "Yellow Card": "fee_table",
                     "Binance": "live", "Remitly": "estimate"}
    assert s["live_fresh"] == 1 and s["estimates"] == 1 and s["fee_tables"] == 2
    assert annotate.provider_group("Yellow Card", "fee_table") == "wise"
    freshness.reset()


def test_routes_through_fee_table_providers_are_table_state():
    class S:
        def __init__(self, via):
            self.via, self.instructions = via, ""

    kinds = {"Yellow Card": "fee_table", "Binance": "live"}
    assert annotate.route_state([S("Yellow Card")], kinds)[0] == "table"
    assert annotate.route_class([S("Yellow Card")], kinds) == "transfer"
    assert annotate.route_state([S("Binance")], kinds)[0] == "live"
