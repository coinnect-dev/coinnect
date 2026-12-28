import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "staleness_check", Path(__file__).resolve().parents[1] / "scripts" / "staleness_check.py")
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)

NOW = 1_800_000_000.0  # 2027-01-15T08:00:00Z
LAST = "2027-01-15T07:55:00Z"


def status(live=60, rows=None, last=LAST):
    return {"summary": {"last_refresh": last, "live_fresh": live},
            "providers": rows if rows is not None else [{"name": "Bitso", "stale": False}]}


def test_ok():
    assert sc.check(status(), 50, ["Bitso"], 1800, now=NOW) == []


def test_few_live_and_stale_key_and_old_refresh():
    p = sc.check(status(live=10, rows=[{"name": "Bitso", "stale": True}],
                        last="2027-01-15T06:00:00Z"), 50, ["Bitso", "Wise"], 1800, now=NOW)
    assert any("last refresh" in x for x in p)
    assert any("only 10 live" in x for x in p)
    assert "Bitso stale" in p and "Wise missing" in p


def test_no_summary_is_a_failure():
    assert sc.check({"providers": []}, 1, [], 1800, now=NOW)


def test_no_default_key_is_a_source_known_to_be_off():
    from coinnect.annotate import KNOWN_OFF
    keys = sc.DEFAULT_KEY.split(",")
    assert "Banxico FIX (MX)" in keys
    assert not set(keys) & set(KNOWN_OFF)


def test_default_keys_pass_without_the_unconfigured_banxico_source():
    keys = sc.DEFAULT_KEY.split(",")
    rows = [{"name": k, "stale": False} for k in
            ["Bitso", "Binance P2P (live)", "Banxico FIX (MX)", "Wise", "Uphold"]]
    assert sc.check(status(rows=rows), 50, keys, 1800, now=NOW) == []
