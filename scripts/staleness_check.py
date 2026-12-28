#!/usr/bin/env python3
"""Fail (exit 1) when Coinnect's rate sources go stale; meant for a systemd
timer whose OnFailure= sends the alert (koa-alert@ -> koa-notify -> Telegram).

Reads the public GET /v1/providers/status. Fails when:
  * the last refresh is older than --max-refresh-age seconds, or
  * fewer than --min-live live providers are fresh, or
  * any provider named in --key is stale or missing.

stdout carries the one-line reason, which is what the alert shows.

Where it runs: on the server that serves the site, from a systemd timer.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime

# "Banxico FIX (MX)" needs no key. "Banxico (MX)" (SIE API) is in annotate.KNOWN_OFF until
# someone sets up its access key, so requiring it here failed every run.
DEFAULT_KEY = "Bitso,Binance P2P (live),Banxico FIX (MX),Wise,Uphold"


def check(status: dict, min_live: int, keys: list[str], max_refresh_age: int,
          now: float | None = None) -> list[str]:
    now = time.time() if now is None else now
    problems = []
    s = status.get("summary") or {}
    last = s.get("last_refresh")
    if not last:
        problems.append("no refresh recorded since the API started")
    else:
        age = now - datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=__import__("datetime").timezone.utc).timestamp()
        if age > max_refresh_age:
            problems.append(f"last refresh {int(age // 60)} min ago")
    live = s.get("live_fresh", 0)
    if live < min_live:
        problems.append(f"only {live} live sources fresh (min {min_live})")
    rows = {p["name"]: p for p in status.get("providers", [])}
    for k in keys:
        p = rows.get(k)
        if p is None:
            problems.append(f"{k} missing")
        elif p.get("stale") or p.get("data_stale"):
            problems.append(f"{k} stale")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="https://coinnect.bot/v1/providers/status")
    ap.add_argument("--min-live", type=int, default=50)
    ap.add_argument("--key", default=DEFAULT_KEY)
    ap.add_argument("--max-refresh-age", type=int, default=1800)
    a = ap.parse_args()
    req = urllib.request.Request(a.url, headers={"User-Agent": "Mozilla/5.0 coinnect-staleness-check"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status = json.load(r)
    except Exception as e:  # noqa: BLE001
        print(f"coinnect: status endpoint unreachable: {e}")
        return 1
    problems = check(status, a.min_live, [k for k in a.key.split(",") if k], a.max_refresh_age)
    if problems:
        print("coinnect stale: " + "; ".join(problems))
        return 1
    print(f"coinnect ok: {status['summary']['live_fresh']} live sources fresh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
