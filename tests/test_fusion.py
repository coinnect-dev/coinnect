from coinnect import base_rates, fusion

IDX = {
    "Market rate": {("USD", "MXN"): 19.60},
    "FloatRates": {("USD", "MXN"): 19.62},
    "Banxico FIX (MX)": {("USD", "MXN"): 19.58},
    "BCB PTAX (BR)": {("USD", "BRL"): 5.0},
    "CurrencyAPI": {("USD", "BRL"): 5.4, ("USD", "MXN"): 19.6},
}
AGES = {"Market rate": 60, "FloatRates": 60, "Banxico FIX (MX)": 20 * 3600, "BCB PTAX (BR)": 3600, "CurrencyAPI": 60}


def test_median_official_and_agreement():
    m = fusion.fuse(IDX, AGES, "USD", "MXN")
    assert m["n"] == 4 and m["rate"] == 19.6 and m["agreement"] == "agree"
    assert m["official"] == {"name": "Banxico FIX (MX)", "rate": 19.58}


def test_stale_sources_are_left_out():
    m = fusion.fuse(IDX, {**AGES, "FloatRates": 3 * 3600, "Banxico FIX (MX)": 80 * 3600}, "USD", "MXN")
    assert {s["name"] for s in m["sources"]} == {"Market rate", "CurrencyAPI"} and m["official"] is None


def test_disagreement_bands():
    m = fusion.fuse(IDX, AGES, "USD", "BRL")           # 5.0 vs 5.4: 8 %
    assert m["agreement"] == "conflict" and m["rate"] is None and m["spread_pct"] > 3
    m = fusion.fuse({"A": {("USD", "XXX"): 100.0}, "B": {("USD", "XXX"): 101.5}}, {}, "USD", "XXX")
    assert m["agreement"] == "differ" and m["rate"] == 100.75


def test_cross_through_usd_and_inverse_and_stablecoin():
    m = fusion.fuse(IDX, AGES, "MXN", "USD")
    assert round(m["rate"], 4) == round(1 / 19.6, 4)
    m = fusion.fuse({"A": {("USD", "MXN"): 20.0, ("USD", "BRL"): 5.0}}, {}, "BRL", "MXN")
    assert m["rate"] == 4.0
    assert fusion.fuse(IDX, AGES, "USDT", "MXN")["rate"] == 19.6


def test_parallel_market_never_has_one_rate():
    m = fusion.fuse({"A": {("USD", "ARS"): 1000.0}}, {}, "USD", "ARS")
    assert m["agreement"] == "parallel" and m["rate"] is None and m["n"] == 1


def test_the_base_rate_is_one_more_candidate_and_no_source_is_none():
    m = fusion.fuse({}, {}, "USD", "MXN", {"MXN": 20.0}, 100)
    assert m["n"] == 1 and m["sources"][0]["name"] == fusion.BASE
    assert fusion.fuse({}, {}, "USD", "MXN") is None


def test_central_bank_of_another_country_is_not_a_reference_for_the_corridor():
    idx = {**IDX, "BanRep (CO)": {("USD", "COP"): 4000.0, ("USD", "MXN"): 19.5},
           "BCCh (CL)": {("USD", "MXN"): 19.4}}
    ages = {**AGES, "BanRep (CO)": 3600, "BCCh (CL)": 3600}
    for f, t in (("USD", "MXN"), ("MXN", "USD")):
        names = {s["name"] for s in fusion.fuse(idx, ages, f, t)["sources"]}
        assert "BanRep (CO)" not in names and "BCCh (CL)" not in names and "Banxico FIX (MX)" in names
    assert fusion.fuse(idx, ages, "USD", "MXN")["official"]["name"] == "Banxico FIX (MX)"
    assert "BanRep (CO)" in {s["name"] for s in fusion.fuse(idx, ages, "USD", "COP")["sources"]}
    assert fusion.belongs_to_corridor("ECB (reference)", "USD", "MXN")


def test_a_gap_filler_already_listed_is_not_counted_twice(monkeypatch):
    monkeypatch.setitem(base_rates._cache, "filled", {"SYP": "FloatRates"})
    m = fusion.fuse({"FloatRates": {("USD", "SYP"): 122.0}}, {}, "USD", "SYP", usd={"SYP": 122.0})
    assert m["n"] == 1
