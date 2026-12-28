#!/usr/bin/env python3
"""Refresh the remittance fee estimates from the World Bank RPW Excel.

    python3 scripts/rpw_to_fees.py            # xlsx -> src/coinnect/data/rpw_<period>.csv
    python3 scripts/rpw_to_fees.py --check    # exit 0 only when the committed CSV is the latest quarter and loads (--offline: skip the xlsx compare)

The Excel (50 MB, never committed) lives at ~/koa-cache/rpw/rpw-latest.xlsx or
the path in $RPW_XLSX. The aggregation is scripts/ingest_rpw.py; this is the
refresh entry point plus the freshness check. Without the xlsx, --check fails; --check --offline only
verifies that the newest committed CSV parses and feeds remittance_adapter.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))
import ingest_rpw  # noqa: E402

XLSX = Path(os.environ.get("RPW_XLSX", Path.home() / "koa-cache" / "rpw" / "rpw-latest.xlsx"))


def latest_period(xlsx: Path) -> str:
    return max(r["period"] for r in ingest_rpw.iter_rows(xlsx))


def check() -> int:
    from coinnect.exchanges import remittance_adapter as ra
    label, rpw = ra.load_rpw()
    if not rpw:
        print("FAIL: committed RPW CSV is empty")
        return 1
    print(f"ok: {len(rpw)} corridors loaded, period {label}")
    if XLSX.exists():
        want = latest_period(XLSX)
        norm = lambda s: "".join(sorted(c for c in s.upper() if c.isalnum()))  # noqa: E731
        if norm(want) != norm(label):
            print(f"FAIL: xlsx has {want}, committed CSV is {label}: run without --check")
            return 1
        print(f"ok: CSV is the latest quarter of {XLSX.name}")
    elif "--offline" in sys.argv:
        print(f"note: {XLSX} not found, freshness not compared (--offline)")
    else:
        print(f"FAIL: {XLSX} not found, cannot prove the CSV is the latest quarter (use --offline to skip)")
        return 1
    return 0


def main(argv):
    if "--check" in argv:
        return check()
    if not XLSX.exists():
        sys.exit(f"missing {XLSX}")
    ingest_rpw.main(["ingest_rpw.py", str(XLSX)])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
