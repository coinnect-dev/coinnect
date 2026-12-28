from types import SimpleNamespace as S

from coinnect import annotate

KINDS = {"Binance": "live", "Binance P2P (live)": "live", "Wise": "live", "Western Union": "estimate"}
USD = {"MXN": 20.0, "BRL": 5.0, "EUR": 0.9, "NGN": 1500.0}


def step(via, text="x"):
    return S(via=via, instructions=text)


def test_state_live_estimate_table_survey():
    assert annotate.route_state([step("Binance"), step("Binance P2P (live)")], KINDS)[0] == "live"
    assert annotate.route_state([step("Binance"), step("Western Union")], KINDS)[0] == "estimate"
    assert annotate.route_state([step("Wise")], KINDS)[0] == "estimate"
    assert annotate.route_state([step("Western Union", "fee from World Bank RPW, Q1 2025")], KINDS)[0] == "survey"


def test_class_transfer_vs_crypto():
    assert annotate.route_class([step("Western Union")], KINDS) == "transfer"
    assert annotate.route_class([step("Wise")], KINDS) == "transfer"
    assert annotate.route_class([step("Binance"), step("Binance P2P (live)")], KINDS) == "crypto"


def test_market_rate_and_parallel_markets():
    assert annotate.market_rate("USD", "MXN", USD) == 20.0
    assert round(annotate.market_rate("EUR", "MXN", USD), 4) == round(20 / 0.9, 4)
    assert annotate.market_rate("USDT", "BRL", USD) == 5.0
    assert annotate.market_rate("USD", "NGN", USD) is None      # parallel market
    assert annotate.market_rate("USD", "XYZ", USD) is None      # not in the reference
    assert annotate.market_rate("USD", "MXN", {}) is None       # reference down


def test_vs_market():
    assert annotate.vs_market_pct(9719, 500, 19.6) == round((9719 / 9800 - 1) * 100, 2)
    assert annotate.vs_market_pct(9719, 500, None) is None
