"""World Bank RPW-backed remittance fees (item 383a5a2b)."""
import csv

import pytest

from coinnect.exchanges import remittance_adapter as ra

ROW = dict(from_ccy="USD", to_ccy="MXN", firm="Western Union", cost_pct="3.99", n="6",
           min_pct="3.24", max_pct="5.14", minutes="60")


def _write(tmp_path, rows):
    p = tmp_path / "rpw_2025_1q.csv"
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(ROW))
        w.writeheader()
        w.writerows(rows)
    return tmp_path


def test_rpw_overrides_static_fee_and_cites_source_and_period(tmp_path):
    d = _write(tmp_path, [ROW])
    wu = [c for c in ra.build_corridors(d) if c[:3] == ("Western Union", "USD", "MXN")]
    assert len(wu) == 1
    _, _, _, fee, minutes, note = wu[0]
    assert fee == 3.99 and minutes == 60  # static table said 4.50 / 30
    assert "World Bank RPW, Q1 2025" in note and "not a live quote" in note
    assert "~est." not in note


def test_static_kept_and_marked_estimate_when_rpw_lacks_corridor(tmp_path):
    d = _write(tmp_path, [ROW])
    sw = [c for c in ra.build_corridors(d) if c[:3] == ("Sendwave", "USD", "KES")]
    assert sw and sw[0][3] == 1.50 and "~est." in sw[0][5]


def test_rpw_only_corridor_is_added_and_unknown_firms_ignored(tmp_path):
    d = _write(tmp_path, [
        dict(ROW, from_ccy="GBP", to_ccy="MXN"),
        dict(ROW, firm="Citibank", from_ccy="USD", to_ccy="XYZ"),
    ])
    cs = ra.build_corridors(d)
    assert any(c[:3] == ("Western Union", "GBP", "MXN") for c in cs)
    assert not any(c[2] == "XYZ" for c in cs)


def test_negative_rpw_cost_is_clamped(tmp_path):
    d = _write(tmp_path, [dict(ROW, cost_pct="-1.63")])
    wu = [c for c in ra.build_corridors(d) if c[:3] == ("Western Union", "USD", "MXN")]
    assert wu[0][3] == 0.0


def test_missing_dataset_falls_back_to_static(tmp_path):
    cs = ra.build_corridors(tmp_path)
    assert cs and all("~est." in c[5] for c in cs)


def test_committed_extract_is_loadable_and_covers_main_corridor():
    label, rpw = ra.load_rpw()
    assert label == "Q3 2025"
    assert rpw[("USD", "MXN", "Remitly")]["fee"] == pytest.approx(5.38)
    assert rpw[("USD", "MXN", "Western Union")]["n"] >= 1


def test_ingest_drops_negative_median_corridors():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location(
        "ingest_rpw", pathlib.Path(__file__).resolve().parent.parent / "scripts" / "ingest_rpw.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    def q(cost, dst="BOL"):
        return {"period": "2025_1Q", "source_code": "ESP", "destination_code": dst, "firm": "Remitly",
                "cc1 total cost %": cost, "speed actual": "Same day"}

    period, out, _ = m.aggregate([q("-44.91"), q("5.0", "MEX"), q("7.0", "MEX")])
    assert period == "2025_1Q"
    assert [(r["to_ccy"], r["cost_pct"]) for r in out] == [("MXN", 6.0)]
