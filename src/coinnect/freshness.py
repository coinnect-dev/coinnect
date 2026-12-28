"""Per-provider freshness: when did each provider last return a usable rate?

Every refresh calls ``record()`` with the edges it kept. A provider that stops
answering keeps its last timestamp, so it shows up as stale instead of
silently vanishing from /v1/providers/status.

Kinds:
  live      - the rate comes from the provider's own endpoint
  estimate  - a published fee table multiplied by a reference FX rate
              (includes Wise and Yellow Card: nothing is read from them)
  fee_table - the rate is live but the fee comes from a hand-kept table (none today)
"""
from __future__ import annotations

import time
from collections import Counter

from coinnect import REFRESH_INTERVAL_S

# A provider is stale after missing three refreshes in a row.
STALE_AFTER_S = 3 * REFRESH_INTERVAL_S

# Providers whose fee is a hand-kept table even though the rate is live.
FEE_TABLE_VIAS: frozenset[str] = frozenset()
# Providers we read nothing from: fee from their price list on the daily base rate.
ESTIMATE_VIAS = frozenset({"Wise", "Yellow Card"})

_state: dict[str, dict] = {}
_last_refresh: dict = {"ts": 0.0, "dropped": Counter()}


def record(edges: list, estimate_vias: set[str], dropped: Counter | None = None,
           now: float | None = None) -> None:
    now = time.time() if now is None else now
    counts = Counter(e.via for e in edges)
    for via, n in counts.items():
        st = _state.setdefault(via, {"first_seen": now})
        kind = ("fee_table" if via in FEE_TABLE_VIAS
                else "estimate" if via in estimate_vias or via in ESTIMATE_VIAS else "live")
        st.update(last_ok=now, edges=n, kind=kind)
    for via, st in _state.items():
        if via not in counts:
            st["edges"] = 0
    _last_refresh["ts"] = now
    _last_refresh["dropped"] = dropped or Counter()


def snapshot(now: float | None = None) -> dict:
    now = time.time() if now is None else now
    rows = []
    for via, st in _state.items():
        age = round(now - st["last_ok"])
        rows.append({
            "name": via,
            "kind": st["kind"],
            "edges_now": st["edges"],
            "age_seconds": age,
            "last_ok": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(st["last_ok"])),
            "stale": age > STALE_AFTER_S or st["edges"] == 0,
            "rejected_edges": _last_refresh["dropped"].get(via, 0),
        })
    rows.sort(key=lambda r: (r["stale"], r["kind"] != "live", r["name"].lower()))
    live = [r for r in rows if r["kind"] == "live"]
    return {
        "last_refresh": (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(_last_refresh["ts"]))
                         if _last_refresh["ts"] else None),
        "refresh_interval_seconds": REFRESH_INTERVAL_S,
        "stale_after_seconds": STALE_AFTER_S,
        "live_fresh": sum(not r["stale"] for r in live),
        "live_stale": sum(r["stale"] for r in live),
        "estimates": sum(r["kind"] == "estimate" for r in rows),
        "fee_tables": sum(r["kind"] == "fee_table" for r in rows),
        "stale_names": [r["name"] for r in rows if r["stale"]],
        "providers": rows,
    }


def coverage_line() -> str:
    """One honest sentence for llms.txt / agent card, built from live data."""
    s = snapshot()
    if not s["providers"]:
        return ("Coverage is measured at every refresh; see GET /v1/providers/status "
                "for the current list.")
    return (f"{s['live_fresh']} rate sources answered live at the last refresh "
            f"(every {REFRESH_INTERVAL_S // 60} minutes), plus {s['estimates']} remittance "
            f"services shown as estimates from their published fees. "
            f"Current list with the age of each rate: GET /v1/providers/status.")


def reset() -> None:  # tests
    _state.clear()
    _last_refresh.update(ts=0.0, dropped=Counter())
