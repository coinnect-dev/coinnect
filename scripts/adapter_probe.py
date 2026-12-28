#!/usr/bin/env python3
"""Probe every Coinnect rate source one by one and say which ones return a
fresh, sane quote right now.

Each source function is called on its own (ccxt exchanges one exchange at a
time) with a timeout. Every edge it returns is grouped by provider name
(``Edge.via``) and checked against a reference mid-market rate:

* fiat->fiat edges are compared with open.er-api.com (one fetch per base);
* stablecoin<->fiat edges treat USDT/USDC/DAI as USD;
* other crypto edges are only checked for a positive, finite rate.

Parallel-market currencies (ARS, VES, NGN, ...) get a wider tolerance because
their street rate legitimately differs from the official mid.

A provider is classed:
  live      - fetched from its own endpoint during this run and sane
  estimate  - published fee table x reference FX rate (no live quote from the
              provider itself); sane but not a provider quote
  insane    - returned edges but most fail the sanity check
  empty     - source ran and returned nothing / raised / timed out

Usage:
  python scripts/adapter_probe.py [--json out.json] [--md out.md] [--timeout 60]

Exit code 0 always (it is a measurement, not a gate); use --min-live N to
make it exit 1 when fewer than N providers are live (for monitoring).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime

import httpx

STABLE = {"USDT", "USDC", "DAI", "USDP", "TUSD", "FDUSD", "PYUSD"}
# Street/parallel rates differ from official mid; allow more room.
PARALLEL = {"ARS", "VES", "NGN", "EGP", "LBP", "BOB", "CUP", "ETB", "SSP", "SDG",
            "MMK", "IRR", "SYP", "ZWL", "TRY", "PKR", "GHS", "KES", "UZS"}
TOL_DEFAULT = 0.06   # 6 % off the mid is already a very bad quote
TOL_PARALLEL = 0.60  # blue/P2P markets can sit far from official

# Source modules whose edges are static fee tables x reference FX: their
# providers are never "live" no matter how sane the number looks.
ESTIMATE_SOURCES = {"remittance", "traditional"}


def _sources():
    from coinnect.exchanges import direct_api_adapter as d
    from coinnect.exchanges import wise_adapter as w
    from coinnect.exchanges import yellowcard_adapter as y
    from coinnect.exchanges import remittance_adapter as r
    from coinnect.exchanges import ccxt_adapter as x

    out = []
    for name, cfg in x.SUPPORTED_EXCHANGES.items():
        out.append((f"ccxt:{name}", "ccxt",
                    (lambda n=name, k=cfg: x.fetch_edges_from_exchange(n, k))))
    out.append(("ccxt:bitso", "ccxt", x.get_bitso_edges))
    out += [
        ("wise", "wise", w.get_wise_edges),
        ("traditional", "traditional", w.get_traditional_edges),
        ("yellowcard", "yellowcard", y.get_yellowcard_edges),
        ("remittance", "remittance", r.get_remittance_edges),
    ]
    for fn in sorted(n for n in dir(d) if n.startswith("get_") and n.endswith("_edges")):
        if fn == "get_cbr_edges":  # disabled in prod (sanctioned country)
            continue
        out.append((f"direct:{fn[4:-6]}", "direct", getattr(d, fn)))
    return out


async def _ref_rates(bases: set[str]) -> dict[str, dict[str, float]]:
    refs: dict[str, dict[str, float]] = {}
    async with httpx.AsyncClient(timeout=20) as cl:
        for b in sorted(bases):
            try:
                r = await cl.get(f"https://open.er-api.com/v6/latest/{b}")
                j = r.json()
                if j.get("result") == "success":
                    refs[b] = j["rates"]
            except Exception:
                pass
    return refs


def _norm(cur: str) -> str:
    return "USD" if cur in STABLE else cur


def _check(edge, refs) -> str:
    """Return 'ok', 'bad' or 'unchecked' for one edge."""
    rate = edge.exchange_rate
    if rate is None or not isinstance(rate, (int, float)) or not math.isfinite(rate) or rate <= 0:
        return "bad"
    a, b = _norm(edge.from_currency), _norm(edge.to_currency)
    if a == b:
        return "ok" if 0.9 < rate < 1.1 else "bad"
    ref = refs.get(a, {}).get(b)
    if not ref:
        return "unchecked"
    tol = TOL_PARALLEL if (a in PARALLEL or b in PARALLEL) else TOL_DEFAULT
    return "ok" if abs(rate / ref - 1) <= tol else "bad"


async def _run_one(label, fn, timeout):
    t0 = time.monotonic()
    try:
        edges = await asyncio.wait_for(fn(), timeout=timeout)
        err = None
    except Exception as e:  # noqa: BLE001 - measurement: record every failure
        edges, err = [], f"{type(e).__name__}: {str(e)[:120]}"
    return label, edges or [], err, round(time.monotonic() - t0, 2)


async def probe(timeout: float) -> dict:
    srcs = _sources()
    sem = asyncio.Semaphore(8)

    async def guarded(label, fn):
        async with sem:
            return await _run_one(label, fn, timeout)

    results = await asyncio.gather(*(guarded(l, f) for l, _, f in srcs))
    kinds = {l: k for l, k, _ in srcs}

    fiat_bases = set()
    for _, edges, _, _ in results:
        for e in edges:
            a = _norm(e.from_currency)
            if len(a) == 3 and a.isalpha():
                fiat_bases.add(a)
    # keep the reference fetch bounded: bases that actually appear on fiat legs
    refs = await _ref_rates({b for b in fiat_bases if b not in {"BTC", "ETH"}} & _fiat_codes())

    sources, providers = [], defaultdict(lambda: {"edges": 0, "ok": 0, "bad": 0,
                                                    "unchecked": 0, "sources": set(),
                                                    "kinds": set(), "sample": None})
    for label, edges, err, secs in results:
        sources.append({"source": label, "kind": kinds[label], "edges": len(edges),
                        "seconds": secs, "error": err})
        for e in edges:
            p = providers[e.via]
            p["edges"] += 1
            p[_check(e, refs)] += 1
            p["sources"].add(label)
            p["kinds"].add(kinds[label])
            if p["sample"] is None and _check(e, refs) == "ok":
                p["sample"] = f"{e.from_currency}->{e.to_currency} {e.exchange_rate:.6g} fee {e.fee_pct}%"

    prov_out = []
    for via, p in sorted(providers.items()):
        checked = p["ok"] + p["bad"]
        if p["kinds"] <= ESTIMATE_SOURCES:
            cls = "estimate"
        elif checked and p["bad"] / checked > 0.5:
            cls = "insane"
        else:
            cls = "live"
        prov_out.append({"provider": via, "class": cls, "edges": p["edges"], "ok": p["ok"],
                         "bad": p["bad"], "unchecked": p["unchecked"],
                         "sources": sorted(p["sources"]), "sample": p["sample"]})

    empty_sources = [s["source"] for s in sources if s["edges"] == 0]
    counts = defaultdict(int)
    for p in prov_out:
        counts[p["class"]] += 1
    return {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "summary": {"sources": len(sources), "sources_empty": len(empty_sources),
                    "providers": len(prov_out), **counts},
        "empty_sources": empty_sources,
        "sources": sources,
        "providers": prov_out,
    }


def _fiat_codes() -> set[str]:
    from coinnect.routing.engine import FIAT_HUBS
    return set(FIAT_HUBS)


def to_md(rep: dict) -> str:
    s = rep["summary"]
    lines = [f"# Coinnect adapter probe — {rep['measured_at']}", "",
             f"Sources called: {s['sources']} (empty or failed: {s['sources_empty']}). "
             f"Providers seen: {s['providers']} — live {s.get('live', 0)}, "
             f"estimate {s.get('estimate', 0)}, insane {s.get('insane', 0)}.", "",
             "## Sources that returned nothing", ""]
    for src in rep["sources"]:
        if src["edges"] == 0:
            lines.append(f"- `{src['source']}` ({src['seconds']} s) {src['error'] or 'no edges'}")
    lines += ["", "## Providers", "", "| provider | class | edges | sane | bad | unchecked | sample |",
              "|---|---|---|---|---|---|---|"]
    for p in rep["providers"]:
        lines.append(f"| {p['provider']} | {p['class']} | {p['edges']} | {p['ok']} | {p['bad']} "
                     f"| {p['unchecked']} | {p['sample'] or ''} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--md")
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--min-live", type=int, default=0)
    a = ap.parse_args()
    rep = asyncio.run(probe(a.timeout))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(rep, f, indent=1)
    md = to_md(rep)
    if a.md:
        with open(a.md, "w") as f:
            f.write(md)
    print(json.dumps(rep["summary"]))
    return 1 if rep["summary"].get("live", 0) < a.min_live else 0


if __name__ == "__main__":
    sys.exit(main())
