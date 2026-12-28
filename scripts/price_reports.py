#!/usr/bin/env python3
"""Latest price reports of the site ("Price is right" / "I got a different price"), grouped by corridor and provider.

Read only. Usage: python3 scripts/price_reports.py [path to history.db] [--days 30] [--last 5]
"""
import argparse
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path


def clean(text) -> str:
    """Visitors write these: nothing that can move the cursor or colour the terminal, or break a table."""
    return "".join(c if c.isprintable() else " " for c in str(text or "")).replace("|", "/")


def num(v) -> str:
    return "-" if v is None else f"{v:,.6g}" if abs(v) < 1 else f"{v:,.2f}"


def groups(conn: sqlite3.Connection, since: str) -> list[tuple[tuple[str, str, str], list[sqlite3.Row]]]:
    conn.row_factory = sqlite3.Row
    out: dict[tuple[str, str, str], list[sqlite3.Row]] = {}
    for r in conn.execute("SELECT * FROM rate_reports WHERE ts >= ? ORDER BY ts DESC, id DESC", (since,)):
        out.setdefault((r["from_currency"], r["to_currency"], r["provider"]), []).append(r)
    return list(out.items())          # the group with the newest report first


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("db", nargs="?", default=str(Path(__file__).resolve().parent.parent / "data" / "history.db"))
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--last", type=int, default=5, help="reports to list per group")
    a = ap.parse_args()
    conn = sqlite3.connect(f"{Path(a.db).resolve().as_uri()}?mode=ro", uri=True)
    if "verdict" not in {r[1] for r in conn.execute("PRAGMA table_info(rate_reports)")}:
        print("no price reports yet: the new version has not started on this database")
        return 1
    found = groups(conn, (datetime.now(UTC) - timedelta(days=a.days)).isoformat())
    print(f"{sum(len(rs) for _, rs in found)} reports in the last {a.days} days, {len(found)} corridor and provider pairs")
    for (f, t, provider), rs in found:
        right, other = (sum(r["verdict"] == v for r in rs) for v in ("confirm", "different"))
        print(f"\n### {clean(f)} to {clean(t)}, {clean(provider)}: {right} right, {other} different, {len(rs) - right - other} by API")
        print("| when (UTC) | answer | sent | shown | arrived | off by | fee | quoted | route | note |\n|---|---|---|---|---|---|---|---|---|---|")
        for r in rs[:a.last]:
            off = f"{(r['reported_rate'] * r['shown_for'] / r['shown_amount'] - 1) * 100:+.2f}%" if r["received_amount"] and r["shown_amount"] else "-"
            print(f"| {r['ts'][:16]} | {clean(r['verdict'] or 'api')} | {num(r['amount'])} | {num(r['shown_amount'])} | {num(r['received_amount'])} | {off} "
                  f"| {num(r['fee_amount'])} | {clean((r['quoted_at'] or '-')[:16])} | {clean(r['route'] or '-')} | {clean(r['note'] or '-')} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
