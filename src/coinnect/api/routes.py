"""
FastAPI routes — /v1/quote, /v1/exchanges, /v1/corridors, /v1/health, /v1/history,
                 /v1/keys (POST), /v1/keys/usage (GET, X-Api-Key header)
"""

import asyncio
import logging
import math
import re
import sqlite3
import time
from collections import OrderedDict, defaultdict
from datetime import datetime, UTC
from typing import Annotated, Literal

from fastapi import APIRouter, Query, HTTPException, Header, Request, Response
from pydantic import BaseModel, Field

from coinnect import alerts
from coinnect import removed
from coinnect.exchanges.ccxt_adapter import SUPPORTED_EXCHANGES
from coinnect.net import client_ip as _get_client_ip
from coinnect.routing import venue_terms
from coinnect.routing.engine import FIAT_HUBS, build_public_quote
from coinnect.routing.fiat_access import not_offered

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1")


# Routing is CPU-bound, so it runs off the event loop and two slots stop a burst of
# quotes from starving everything else. Results are valid until the edges change.
_routing_slots = asyncio.Semaphore(2)
_ROUTE_CACHE_MAX = 512
_route_cache: OrderedDict[tuple, tuple] = OrderedDict()
_route_cache_edges_ts: float = -1.0


async def _public_quote(all_edges: list, edges_ts: float, from_: str, to: str, amount: float):
    global _route_cache_edges_ts
    if edges_ts != _route_cache_edges_ts:
        _route_cache.clear()
        _route_cache_edges_ts = edges_ts
    key = (from_, to, amount)
    if key in _route_cache:
        _route_cache.move_to_end(key)
        return _route_cache[key]
    async with _routing_slots:
        if key in _route_cache:  # computed while this request waited for a slot
            return _route_cache[key]
        value = await asyncio.to_thread(build_public_quote, all_edges, from_, to, amount)
    if edges_ts == _route_cache_edges_ts:
        _route_cache[key] = value
        while len(_route_cache) > _ROUTE_CACHE_MAX:
            _route_cache.popitem(last=False)
    return value


def _rate_limit_error(info: dict) -> HTTPException:
    """A 429 that says what ran out, when it comes back, and what to do. The body keeps the plain
    ``detail`` string; Retry-After (seconds) and X-RateLimit-Reason/-Tier carry it for machines and the page."""
    from coinnect.db.keys import seconds_to_reset
    tier   = info.get("tier", "anonymous")
    limit  = info.get("limit", 0)
    reason = info.get("reason", "limit_reached")
    wait = seconds_to_reset(reason)
    key_hint = "Get a free API key at https://coinnect.bot/#api: 1,000/day, 100/hour, no signup."

    if reason == "hourly_limit":
        detail = (f"You can only make {limit} searches per hour on the {tier} plan. "
                  f"Try again at the top of the next hour. {key_hint}")
    elif reason == "daily_limit":
        detail = (f"You can only make {limit} searches per day on the {tier} plan. "
                  f"Try again tomorrow (the day resets at 00:00 UTC). {key_hint}")
    elif reason == "site_busy":
        detail = "The site is very busy right now. Try again in a few minutes."
    else:
        detail = f"Rate limit reached. {key_hint}"
    return HTTPException(status_code=429, detail=detail, headers={"Retry-After": str(wait), "X-RateLimit-Reason": reason, "X-RateLimit-Tier": tier})


async def _log_search(from_c, to_c, amount, routes_found, api_key, user_agent, source):
    import asyncio as _aio
    loop = _aio.get_event_loop()
    from coinnect.db.analytics import log_search
    await loop.run_in_executor(None, log_search, from_c, to_c, amount, routes_found, api_key, user_agent, source)


# ── Response models ────────────────────────────────────────────────────────────

class StepOut(BaseModel):
    step: int
    from_currency: str
    to_currency: str
    via: str
    fee_pct: float
    estimated_minutes: int
    instructions: str
    exchange_rate: float = 1.0
    min_amount: float | None = None
    max_amount: float | None = None
    # what this number leaves out (see coinnect.routing.venue_terms)
    fee_status: str | None = None     # included | unverified | not_included
    fee_note: str | None = None
    quoted_for: dict | None = None    # {amount, currency}: the size the price was asked for, when it was only one
    access: str | None = None         # confirmed | unconfirmed: did we read that the venue takes this fiat in its home country


class RouteOut(BaseModel):
    rank: int
    label: str
    access_first: bool = False    # first because we confirmed the sender can use it; another route delivers more
    total_cost_pct: float
    total_time_minutes: int
    you_send: float
    they_receive: float
    they_receive_currency: str
    steps: list[StepOut]
    # where the number comes from and how it compares with the market (see coinnect.annotate)
    state: str | None = None          # live | estimate | survey | table
    state_note: str | None = None
    kind: str | None = None           # crypto | transfer
    vs_market_pct: float | None = None
    fees_not_included: list[str] = []  # bank_deposit | bank_withdrawal | network_transfer | trading_fee
    time_not_included: list[str] = []  # bank_deposit | bank_withdrawal: a bank transfer can take 0 to 3 business days


class AmountRange(BaseModel):
    min: float
    max: float | None


class QuoteOut(BaseModel):
    from_currency: str
    to_currency: str
    amount: float
    generated_at: datetime
    amount_range: AmountRange | None = None
    market_rate: float | None = None   # fused mid-market, units of `to` per 1 `from`; None where sources conflict
    market: dict | None = None         # how it was fused: n, spread_pct, agreement, official, sources[] (coinnect.fusion)
    rates_age_seconds: int | None = None  # since the last refresh that finished
    stale: bool = False                # True after three refreshes missed: do not call these prices live
    routes: list[RouteOut]
    not_offered: list[dict] = []       # venues left out because they do not serve the country of that currency


# ── Endpoints ──────────────────────────────────────────────────────────────────

@router.get("/quote/instant", summary="Instant cached quote for popular corridors")
async def quote_instant(
    from_: str = Query(..., alias="from"),
    to: str = Query(..., description="Destination currency"),
    amount: float = Query(..., gt=0, allow_inf_nan=False),
):
    """Return a pre-computed quote for tracked corridors. 204 when nothing is cached:
    a miss is the normal case for most amounts, not an error."""
    import time
    from coinnect import REFRESH_INTERVAL_S
    from coinnect.main import _quote_cache, quote_cache_key
    cached = _quote_cache.get(quote_cache_key(from_.upper(), to.upper(), amount))
    # one refresh interval plus the refresh's own run time and some slack
    if not cached or (time.monotonic() - cached["ts"]) > REFRESH_INTERVAL_S + 120:
        return Response(status_code=204)
    result = cached["result"]
    return {
        "from_currency": result.from_currency,
        "to_currency": result.to_currency,
        "amount": result.amount,
        "generated_at": result.generated_at.isoformat().replace("+00:00", "Z"),
        "cached": True,
        "cache_age_seconds": round(time.monotonic() - cached["ts"]),
        "routes": [
            {
                "rank": r.rank, "label": r.label,
                "total_cost_pct": r.total_cost_pct,
                "total_time_minutes": r.total_time_minutes,
                "you_send": r.you_send, "they_receive": r.they_receive,
                "they_receive_currency": r.they_receive_currency,
                "steps": [{"step": s.step, "from_currency": s.from_currency,
                           "to_currency": s.to_currency, "via": s.via,
                           "fee_pct": s.fee_pct, "estimated_minutes": s.estimated_minutes,
                           "instructions": s.instructions, "exchange_rate": s.exchange_rate,
                           "min_amount": s.min_amount, "max_amount": s.max_amount}
                          for s in r.steps]
            } for r in result.routes
        ],
    }


@router.get("/quote", response_model=QuoteOut, summary="Get ranked transfer routes")
async def quote(
    request: Request,
    from_: str = Query(..., alias="from", description="Source currency, e.g. USD"),
    to: str = Query(..., description="Destination currency, e.g. NGN"),
    amount: float = Query(..., gt=0, le=1e15, allow_inf_nan=False, description="Amount in source currency"),
    x_api_key: str | None = Header(None),
    user_agent: str | None = Header(None),
):
    """
    Find the cheapest routes to send money from one currency to another.

    Returns routes ranked by total cost. Each route may have multiple steps
    across different exchanges. Coinnect never executes transfers — it only
    shows you the path.

    Safe to call from AI agents as a tool/function.
    """
    from_ = from_.upper()
    to = to.upper()
    if from_ == to:
        raise HTTPException(400, "from and to are the same currency.")

    # ── Rate limiting (skipped for paid MPP requests) ────────────────────────
    if not getattr(request.state, "mpp_paid", False):
        from coinnect.db.keys import (check_rate_limit, check_anonymous, check_first_party,
                                      is_first_party, is_internal)
        if x_api_key:
            allowed, info = check_rate_limit(x_api_key)
            if not allowed:
                raise _rate_limit_error(info)
        else:
            ip = _get_client_ip(request)
            internal = is_internal(ip)
            if internal:
                pass        # our own agents and monitors on the tailnet never use a visitor's quota
            elif is_first_party(request.headers):
                allowed, info = check_first_party(ip)    # the site's own pages: own, larger allowance
                if not allowed:
                    raise _rate_limit_error(info)
            else:
                allowed, info = check_anonymous(ip)      # anonymous API clients: 20/day, 50/hour
                if not allowed:
                    raise _rate_limit_error(info)

    # ── Fetch edges from background cache (instant, no network calls) ────────
    from coinnect.main import get_edges_snapshot
    snapshot = get_edges_snapshot()
    all_edges = snapshot["edges"]
    if not all_edges:
        raise HTTPException(503, detail="Exchange data is loading — please retry in 30 seconds")
    result, amount_limits = await _public_quote(all_edges, snapshot["ts"], from_, to, amount)
    amount_range = AmountRange(min=amount_limits[0], max=amount_limits[1]) if amount_limits else None

    source = "api" if x_api_key else ("internal" if locals().get("internal") else "web")
    asyncio.create_task(_log_search(from_, to, amount, len(result.routes), x_api_key, user_agent, source))

    from coinnect import annotate, freshness, fusion, sanity
    fresh = freshness.snapshot()["providers"]
    kinds = {p["name"]: p["kind"] for p in fresh}
    usd = await sanity.reference_usd_rates()
    market = fusion.fuse(fusion.index(all_edges, snapshot["ts"]), {p["name"]: p["age_seconds"] for p in fresh},
                         from_, to, usd, sanity.reference_age_s())
    mid = market["rate"] if market else annotate.market_rate(from_, to, usd)

    # No venue can carry it: with a reference rate we say so and show only that rate (200, routes []);
    # with nothing at all the pair is unknown (404).
    if not result.routes and not market and not mid:
        raise HTTPException(
            404,
            f"No routes found for {from_} → {to}. "
            "This corridor may not be supported yet. "
            "Check /v1/corridors for supported pairs."
        )


    age = max(0, round(time.monotonic() - snapshot["ts"]))
    stale = age > freshness.STALE_AFTER_S

    def _route(r) -> RouteOut:
        state, note = annotate.route_state(r.steps, kinds)
        kind = annotate.route_class(r.steps, kinds)
        if stale:
            note = f"The rates are {age // 60} minutes old: the last refreshes did not finish"
        return RouteOut(
            rank=r.rank,
            label=r.label,
            access_first=r.access_first,
            total_cost_pct=r.total_cost_pct,
            total_time_minutes=r.total_time_minutes,
            you_send=r.you_send,
            they_receive=r.they_receive,
            they_receive_currency=r.they_receive_currency,
            steps=[StepOut(**s.__dict__, **venue_terms.step_terms(s.via, s.from_currency, s.to_currency, kind)) for s in r.steps],
            state=state,
            state_note=note,
            kind=kind,
            **venue_terms.route_terms(r.steps, kind, lambda c: c in FIAT_HUBS),
            vs_market_pct=annotate.vs_market_pct(r.they_receive, r.you_send, mid),
        )

    return QuoteOut(
        from_currency=result.from_currency,
        to_currency=result.to_currency,
        amount=result.amount,
        generated_at=result.generated_at,
        amount_range=amount_range,
        market_rate=round(mid, 6) if mid else None,
        market=market,
        rates_age_seconds=age,
        stale=stale,
        routes=[_route(r) for r in result.routes],
        not_offered=not_offered(all_edges, from_, to),
    )


@router.get("/exchanges", summary="List integrated exchanges")
async def exchanges():
    """List all exchanges currently integrated into Coinnect."""
    return {
        "exchanges": [
            {"name": name.capitalize(), "type": "crypto_exchange", "api": "ccxt"}
            for name in SUPPORTED_EXCHANGES
        ] + [
            {"name": "Wise", "type": "fiat_transfer", "api": "estimate"},
            {"name": "Yellow Card", "type": "crypto_to_fiat", "api": "estimate", "region": "Africa"},
        ],
        "removed": list(removed.REMOVED),
    }


@router.get("/providers/status", summary="Provider freshness status")
async def providers_status():
    """Returns freshness and edge count per provider — used by frontend to sort provider list."""
    from coinnect.main import get_cached_edges
    import time
    from coinnect.exchanges.direct_api_adapter import (
        _bitso_cache, _coingecko_cache, _valr_cache,
        _wazirx_cache, _satoshitango_cache,
        _floatrates_cache, _yadio_cache, _bluelytics_cache,
        _criptoya_cache, _bcb_cache, _banxico_cache, _trm_cache,
        _frankfurter_cache, _currencyapi_cache, _binance_p2p_cache,
        _uphold_cache, _banguat_cache, _bcrp_cache,
    )

    now = time.monotonic()
    # Map provider name → cache timestamp
    cache_map = {
        'Bitso': _bitso_cache, 'CoinGecko (market)': _coingecko_cache,
        'VALR': _valr_cache, 'WazirX': _wazirx_cache,
        'SatoshiTango': _satoshitango_cache, 'FloatRates': _floatrates_cache,
        'Yadio (P2P)': _yadio_cache, 'Bluelytics (AR)': _bluelytics_cache,
        'CriptoYa': _criptoya_cache, 'BCB PTAX (BR)': _bcb_cache,
        'Banxico (MX)': _banxico_cache, 'TRM (CO)': _trm_cache,
        'Frankfurter': _frankfurter_cache, 'CurrencyAPI': _currencyapi_cache,
        'Binance P2P (live)': _binance_p2p_cache, 'Uphold': _uphold_cache,
        'Banguat (GT)': _banguat_cache, 'BCRP (PE)': _bcrp_cache,
    }

    from coinnect import source_health

    edges = get_cached_edges()
    if not edges:
        return {"providers": [], "sources": source_health.report(), "removed": list(removed.REMOVED)}

    providers: dict[str, dict] = {}
    for e in edges:
        via = e.via
        if via not in providers:
            providers[via] = {"name": via, "edges": 0, "corridors": set()}
        providers[via]["edges"] += 1
        providers[via]["corridors"].add(f"{e.from_currency}-{e.to_currency}")

    result = []
    for via, info in providers.items():
        # Find cache age
        cache = cache_map.get(via)
        ts = cache.get("ts", 0) if cache else 0
        age_sec = round(now - ts) if ts > 0 else None
        result.append({
            "name": info["name"],
            "edges": info["edges"],
            "corridors": len(info["corridors"]),
            "age_seconds": age_sec,
        })
    # Sort: freshest first (lowest age), None (no cache) last
    result.sort(key=lambda x: (x["age_seconds"] is None, x["age_seconds"] or 999999))

    # Freshness of every provider (not only the cached ones), estimates marked.
    from coinnect import annotate, freshness
    fr = freshness.snapshot()
    by_name = {r["name"]: r for r in fr["providers"]}
    for row in result:
        f = by_name.get(row["name"])
        if f:
            row["kind"] = f["kind"]
            row["last_ok"] = f["last_ok"]
            row["stale"] = f["stale"]
            row["rejected_edges"] = f["rejected_edges"]
            if row["age_seconds"] is None:
                row["age_seconds"] = f["age_seconds"]
        # an adapter serving its own cache for over a day means a dead upstream
        row["data_stale"] = bool(row["age_seconds"] and row["age_seconds"] > 26 * 3600)
        row["group"] = annotate.provider_group(row["name"], row.get("kind", "live"))
    present = {r["name"] for r in result}
    gone = [{"name": r["name"], "kind": r["kind"], "edges": 0, "corridors": 0,
             "age_seconds": r["age_seconds"], "last_ok": r["last_ok"], "stale": True,
             "rejected_edges": 0, "data_stale": True,
             "group": annotate.provider_group(r["name"], r["kind"])}
            for r in fr["providers"] if r["name"] not in present]
    summary = {k: fr[k] for k in ("last_refresh", "refresh_interval_seconds",
                                  "stale_after_seconds", "live_fresh", "live_stale",
                                  "estimates", "fee_tables", "stale_names")}
    allp = result + gone
    answering = {r["name"] for r in allp if not r.get("stale") and r.get("edges")}
    summary["not_answering"] = (
        [{"name": r["name"], "why": "no fresh answer"} for r in allp if r.get("stale")]
        + [{"name": n, "why": why} for n, why in annotate.KNOWN_OFF.items() if n not in answering and n not in present]
    )
    return {"providers": allp, "total_edges": len(edges), "summary": summary,
            "sources": source_health.report(), "removed": list(removed.REMOVED)}


@router.get("/corridors", summary="List active currency corridors")
async def corridors():
    """Returns the most commonly used currency pairs."""
    return {
        "corridors": [
            {"from": "USD", "to": "MXN", "via": ["Wise", "Coinbase+USDC+Bitso", "SPEI"]},
            {"from": "USD", "to": "BRL", "via": ["Wise", "Coinbase+USDC", "PIX"]},
            {"from": "USD", "to": "NGN", "via": ["Coinbase+USDC+Yellow Card", "Wise"]},
            {"from": "USD", "to": "KES", "via": ["Coinbase+USDC+Yellow Card", "Wise"]},
            {"from": "USD", "to": "GHS", "via": ["Coinbase+USDC+Yellow Card", "Wise"]},
            {"from": "USD", "to": "PHP", "via": ["Wise", "Binance+USDC"]},
            {"from": "USD", "to": "INR", "via": ["Wise", "Coinbase+USDC"]},
            {"from": "USD", "to": "ARS", "via": ["Binance+USDC", "Wise"]},
            {"from": "EUR", "to": "USD", "via": ["Wise"]},
            {"from": "MXN", "to": "USD", "via": ["Wise", "Bitso+USDC"]},
        ]
    }


@router.get("/history", summary="Historical fee rates for a corridor")
async def history(
    from_: str = Query(..., alias="from", description="Source currency, e.g. USD"),
    to: str = Query(..., description="Destination currency, e.g. NGN"),
    days: int = Query(None, ge=1, le=365),
    minutes: int = Query(None, ge=15, le=43200),
):
    """
    Returns time-series of the best route's fee% and received amount for a corridor.
    Snapshots captured every 5 minutes for key corridors.
    """
    from coinnect.db.history import SERIES_NOTE, get_history, get_stats
    if minutes is not None:
        minutes_back = minutes
    elif days is not None:
        minutes_back = days * 24 * 60
    else:
        minutes_back = 7 * 24 * 60

    points = get_history(from_.upper(), to.upper(), minutes_back)
    stats = get_stats(from_.upper(), to.upper(), minutes_back)
    return {
        "from_currency": from_.upper(),
        "to_currency": to.upper(),
        "minutes": minutes_back,
        "points": points,
        "stats": stats,
        "series_note": SERIES_NOTE,
    }


@router.get("/history/providers", summary="Per-provider rate history for a corridor")
async def history_providers(
    from_: str = Query(..., alias="from"),
    to: str = Query(...),
    days: int = Query(None, ge=1, le=365),
    minutes: int = Query(None, ge=15, le=43200),
):
    """
    Returns historical cost_pct per provider/route for a given corridor.
    Use this to compare e.g. Wise vs Binance P2P vs Strike over time for USD→MXN.
    """
    from coinnect.db.history import get_provider_history
    if minutes is not None:
        minutes_back = minutes
    elif days is not None:
        minutes_back = days * 24 * 60
    else:
        minutes_back = 7 * 24 * 60
    data = get_provider_history(from_.upper(), to.upper(), minutes_back)
    return {
        "from_currency": from_.upper(),
        "to_currency": to.upper(),
        "minutes": minutes_back,
        "providers": data,
    }


@router.get("/snapshot/daily", summary="Full daily rate snapshot (CSV) — open data")
async def snapshot_daily(
    date: str | None = Query(None, description="YYYY-MM-DD, defaults to today UTC"),
):
    """
    Download a full-day CSV snapshot of best-route rates for all tracked corridors.

    Each row = one 5-minute capture: corridor, amount, best cost %, received amount, provider path.

    Free, no key required. Intended for researchers, bots, and bulk analysis.
    Publish the data: cite as Coinnect Open Rate Data (coinnect.bot).
    """
    import io, csv
    from coinnect.db.history import DB_PATH, REMOVED_NOTE, _connect, _normalize_ts

    if date:
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(400, "date must be YYYY-MM-DD")
        day = date
    else:
        day = datetime.now(UTC).strftime("%Y-%m-%d")

    ts = _normalize_ts("captured_at")
    with _connect() as conn:
        rows = conn.execute(f"""
            SELECT captured_at, from_currency, to_currency, amount,
                   best_cost_pct, best_time_min, they_receive, best_via
            FROM rate_snapshots
            WHERE substr({ts}, 1, 10) = ? AND shown(best_via)
            ORDER BY captured_at ASC
        """, (day,)).fetchall()

    if not rows:
        raise HTTPException(404, f"No data for {day} yet. Snapshots are captured every 5 minutes for key corridors. {REMOVED_NOTE}")

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["captured_at_utc","from_currency","to_currency","amount","best_cost_pct","best_time_min","they_receive","best_via"])
    for r in rows:
        w.writerow([r["captured_at"], r["from_currency"], r["to_currency"], r["amount"],
                    r["best_cost_pct"], r["best_time_min"], r["they_receive"], r["best_via"]])

    from fastapi.responses import Response
    filename = f"coinnect-rates-{day}.csv"
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/snapshot/meta", summary="Available daily snapshots — open data")
async def snapshot_meta():
    """List available dates with row counts. Use with /v1/snapshot/daily?date=YYYY-MM-DD."""
    from coinnect.db.history import REMOVED_NOTE, SERIES_NOTE, _connect, _normalize_ts
    ts = _normalize_ts("captured_at")
    with _connect() as conn:
        rows = conn.execute(f"""
            SELECT substr({ts}, 1, 10) as day, COUNT(*) as rows
            FROM rate_snapshots
            WHERE shown(best_via)
            GROUP BY day
            ORDER BY day DESC
            LIMIT 90
        """).fetchall()
    return {
        "dataset": "Coinnect Open Rate Data",
        "description": "Best-route fee% and received amount for key corridors, captured every 5 minutes.",
        "license": "CC-BY 4.0",
        "cite_as": "Coinnect (coinnect.bot) Open Rate Data",
        "download": "/v1/snapshot/daily?date=YYYY-MM-DD",
        "series_note": SERIES_NOTE,
        "removed_note": REMOVED_NOTE,
        "available_days": [{"date": r["day"], "rows": r["rows"]} for r in rows],
    }


@router.get("/snapshot/{snapshot_id}", summary="Permalink for a specific rate snapshot")
async def snapshot_permalink(snapshot_id: int):
    """
    Returns the full route data for a specific snapshot ID.

    Use this to deep-link a specific rate comparison: `/rates/{id}` renders a
    human-readable page. The snapshot is immutable — it records exactly what
    rates were available at capture time (UTC).
    """
    from coinnect.db.history import get_snapshot_by_id
    snap = get_snapshot_by_id(snapshot_id)
    if not snap:
        raise HTTPException(404, f"Snapshot #{snapshot_id} not found.")
    return snap


@router.api_route("/health", methods=["GET", "HEAD"], summary="API health check")
async def health():
    return {
        "ok": True,
        "status": "live",
        "version": "2026.11.02.2",
        "exchanges_online": len(SUPPORTED_EXCHANGES) + 2,
        "checked_at": datetime.now(UTC).isoformat(),
    }


# ── API Key endpoints ─────────────────────────────────────────────────────────

# Rate limit key creation: max 5 keys per IP per hour
_key_create_timestamps: dict[str, list[float]] = defaultdict(list)
_KEY_CREATE_MAX_PER_HOUR = 5


@router.post("/keys", summary="Generate a self-serve API key", tags=["API Keys"])
async def create_key(request: Request, label: str | None = Query(None, max_length=80)):
    """
    Generate an API key instantly — no signup, no email, no password.

    The key is issued in the **free** tier (1,000 requests/day, 100/hour).
    Store it safely: it cannot be recovered if lost (generate a new one).

    Use it as the `X-Api-Key` header:
    ```
    curl -H "X-Api-Key: cn_..." https://coinnect.bot/v1/quote?from=USD&to=MXN&amount=500
    ```
    """
    # Rate limit key creation by IP
    ip = _get_client_ip(request)
    now = time.monotonic()
    timestamps = _key_create_timestamps[ip]
    _key_create_timestamps[ip] = [t for t in timestamps if now - t < 3600]
    if len(_key_create_timestamps[ip]) >= _KEY_CREATE_MAX_PER_HOUR:
        raise HTTPException(429, "Too many keys created — max 5 per hour. Try again later.")
    _key_create_timestamps[ip].append(now)

    from coinnect.db.keys import create_key as _create_key, TIER_LIMITS
    api_key = _create_key(tier="free", label=label)
    limits = TIER_LIMITS["free"]
    return {
        "api_key": api_key,
        "tier": "free",
        "limit_per_day": limits["day"],
        "limit_per_hour": limits["hour"],
        "message": "Store this key — it cannot be recovered. Generate a new one if lost.",
        "usage": "GET /v1/keys/usage  with header  X-Api-Key: <your key>",
    }


# ── Rate verification ─────────────────────────────────────────────────────────

# Rate limit: 10 reports per IP per hour
_verify_timestamps: dict[str, list[float]] = defaultdict(list)
_VERIFY_MAX_PER_HOUR = 10


Money = Annotated[float, Field(gt=0, le=1e12, allow_inf_nan=False)]


class RateReport(BaseModel):
    from_currency: str = Field(min_length=2, max_length=10)
    to_currency: str = Field(min_length=2, max_length=10)
    provider: str = Field(min_length=1, max_length=100)
    rate: float | None = Field(None, le=1e12, allow_inf_nan=False)  # the exchange rate you observed; may be left out with received_amount and amount
    fee_pct: float | None = Field(None, ge=-100, le=100, allow_inf_nan=False)  # the fee percentage if known
    amount: Money | None = None  # the amount you were quoting
    # the price check of the home page
    verdict: Literal["confirm", "different"] | None = None
    shown_amount: Money | None = None     # what Coinnect said would arrive, in to_currency
    shown_for: Money | None = None        # the amount of that quote, when it is not `amount`
    received_amount: Money | None = None  # what really arrived, in to_currency
    fee_amount: float | None = Field(None, ge=0, le=1e12, allow_inf_nan=False)  # a fee paid on top, in from_currency
    route: str | None = Field(None, max_length=400, description="Every step in order: USD>Kraken>USDC>Bitso>MXN")
    quoted_at: datetime | None = None     # when the quote was made
    note: str | None = Field(None, max_length=280)


def _plain(text: str | None) -> str | None:
    """One line of printable text (no control or direction characters). It is escaped wherever it is shown."""
    if text is None:
        return None
    return " ".join("".join(c if c.isprintable() else " " for c in text).split()) or None


@router.post("/verify", summary="Report a real rate you observed", tags=["Community"])
async def verify_rate(request: Request, body: RateReport):
    """
    Report the actual rate you see at a provider, or say whether a price shown by Coinnect was right.

    Anyone can report, without an account. A person reviews the reports: they never change a price
    or the order of the routes by themselves. With `verdict`, send also `amount`, `shown_amount` and `route`;
    `different` needs `received_amount`. A second `confirm` of the same route on the same day is not counted again.
    """
    # Rate limit by IP
    ip = _get_client_ip(request)
    now_mono = time.monotonic()
    if len(_verify_timestamps) > 5000:          # addresses with nothing in the last hour are forgotten
        for old in [k for k, v in _verify_timestamps.items() if not v or now_mono - v[-1] >= 3600]:
            del _verify_timestamps[old]
    timestamps = _verify_timestamps[ip]
    _verify_timestamps[ip] = [t for t in timestamps if now_mono - t < 3600]
    if len(_verify_timestamps[ip]) >= _VERIFY_MAX_PER_HOUR:
        raise HTTPException(429, "Too many rate reports — max 10 per hour. Try again later.")
    _verify_timestamps[ip].append(now_mono)

    # Basic validation
    for code in (body.from_currency, body.to_currency):
        if not re.fullmatch(r"[A-Za-z0-9]{2,10}", code):
            raise HTTPException(400, "currency codes are 2 to 10 letters or digits")
    provider = _plain(body.provider)
    if not provider:
        raise HTTPException(400, "provider is missing")
    route = _plain(body.route)
    if body.verdict:
        if body.amount is None or body.shown_amount is None or not route:
            raise HTTPException(400, "verdict needs amount, shown_amount and route")
        if body.verdict == "different":
            if body.received_amount is None:
                raise HTTPException(400, "received_amount is missing")
            if body.fee_amount is not None and body.fee_amount > body.amount:
                raise HTTPException(400, "fee_amount cannot be more than amount")
    rate = body.received_amount / body.amount if body.received_amount and body.amount else body.rate
    if body.verdict:
        shown = body.shown_amount / (body.shown_for or body.amount)
        rate = shown if body.verdict == "confirm" else rate
        if not shown or not 0.1 <= rate / shown <= 10:
            raise HTTPException(400, "received_amount is more than 10 times away from the price shown")
    if rate is None or not math.isfinite(rate) or rate <= 0:
        raise HTTPException(400, "rate must be positive")

    from coinnect.db.analytics import save_rate_report
    from coinnect.db.visits import visitor_id
    try:
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        report_id = save_rate_report(
            from_c=body.from_currency,
            to_c=body.to_currency,
            provider=provider,
            rate=rate,
            fee_pct=body.fee_pct,
            amount=body.amount,
            source="web" if body.verdict else "api",
            # a code that changes every day and matches nothing else we store; the IP is not written.
            # From the address alone: with the browser in it, changing the user agent would allow a second confirm
            fingerprint=visitor_id(ip, "", f"rate-report {day}"),
            verdict=body.verdict,
            shown_amount=body.shown_amount,
            shown_for=body.shown_for or (body.amount if body.verdict else None),
            received_amount=body.received_amount if body.verdict != "confirm" else None,
            fee_amount=body.fee_amount,
            route=route,
            quoted_at=body.quoted_at.isoformat() if body.quoted_at else None,
            note=_plain(body.note),
        )
    except (sqlite3.Error, OSError) as e:
        logger.error(f"rate report not saved: {e}")
        raise HTTPException(503, "The report could not be saved. Try again later.")
    return {
        "ok": True,
        "report_id": report_id,
        "already": report_id is None,
        "message": "Thanks! A person reviews every report before it changes any estimate.",
    }


# ── Rate alerts ───────────────────────────────────────────────────────────────

_alert_timestamps: dict[str, list[float]] = defaultdict(list)
_ALERTS_MAX_PER_HOUR = 5


def _alerts_on() -> None:
    if not alerts.enabled():
        raise HTTPException(404, "Rate alerts are not available.")


class RateAlert(BaseModel):
    from_currency: str
    to_currency: str
    amount: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)
    rate: float = Field(gt=0, allow_inf_nan=False, description="Units of to_currency received per unit of from_currency, after all fees")
    webhook_url: str = Field(max_length=500, description="https address that receives one POST")


@router.post("/alerts", status_code=201, summary="Get one webhook call when a corridor reaches your rate", tags=["Alerts"],
             include_in_schema=alerts.enabled())
async def create_alert(request: Request, body: RateAlert):
    """
    No account and no email. We first POST `{"type": "challenge", "challenge": "..."}` to your address and keep the
    alert only if a 2xx answer contains that value. When the best route gives your rate or better we POST
    `{"type": "rate_alert", ...}` once and delete the alert. It also ends after 90 days.
    Keep the `id`: `DELETE /v1/alerts/{id}` cancels it.
    """
    from coinnect.seo_pages import CURRENCY_NAMES

    _alerts_on()

    from_c, to_c = body.from_currency.upper(), body.to_currency.upper()
    if from_c not in CURRENCY_NAMES or to_c not in CURRENCY_NAMES or from_c == to_c:
        raise HTTPException(400, "Unknown currency pair.")
    ip = _get_client_ip(request)
    now_mono = time.monotonic()
    _alert_timestamps[ip] = [t for t in _alert_timestamps[ip] if now_mono - t < 3600]
    if len(_alert_timestamps[ip]) >= _ALERTS_MAX_PER_HOUR:
        raise HTTPException(429, "Too many alerts from this address: 5 per hour. Try again later.")
    _alert_timestamps[ip].append(now_mono)
    try:
        return await alerts.create(from_c, to_c, body.amount, body.rate, body.webhook_url.strip())
    except alerts.AlertError as e:
        raise HTTPException(400, str(e)) from None


@router.delete("/alerts/{alert_id}", summary="Cancel a rate alert", tags=["Alerts"], include_in_schema=alerts.enabled())
async def delete_alert(alert_id: str):
    _alerts_on()
    if not alerts.delete(alert_id):
        raise HTTPException(404, "No alert with that id. It may have been delivered already.")
    return {"ok": True}


@router.get("/quests", summary="Open rate verification bounties", tags=["Community"])
async def list_quests():
    """
    Lists open quests — corridors where Coinnect needs real rate data.
    Bots and humans can claim quests by submitting a rate report via POST /v1/verify.
    """
    from coinnect.db.analytics import get_open_quests
    return {
        "quests": get_open_quests(),
        "how_to_claim": "POST /v1/verify with the corridor and provider, then POST /v1/quests/{id}/claim with your report_id",
    }


@router.post("/quests/{quest_id}/claim", summary="Claim a quest with your rate report", tags=["Community"])
async def claim_quest_endpoint(quest_id: int, report_id: int = Query(...), request: Request = None):
    """Claim a completed quest by linking it to your rate report."""
    from coinnect.db.analytics import claim_quest as _claim
    result = _claim(quest_id, report_id, _get_client_ip(request))
    if not result:
        raise HTTPException(404, "Quest not found, already claimed, or the report does not match its corridor and provider")
    return {
        "ok": True,
        "quest_id": quest_id,
        "status": "claimed",
        "message": "Quest claimed! Reward will be distributed in the next payout cycle.",
    }


_contributor_timestamps: dict[str, list[float]] = defaultdict(list)
_CONTRIBUTORS_MAX_PER_HOUR = 5


class ContributorSignup(BaseModel):
    name: str = Field(min_length=1, max_length=100)  # agent name or human name
    type: str = Field("agent", max_length=20)  # agent or human
    url: str | None = Field(None, max_length=300)  # agent URL or website
    corridors: list[Annotated[str, Field(max_length=21)]] | None = Field(None, max_length=50)  # corridors they can verify, e.g. ["USD-MXN", "EUR-NGN"]
    capabilities: str | None = Field(None, max_length=300)  # what they can do: "visual_verification", "api_scraping", "local_rates"
    contact: str | None = Field(None, max_length=200)  # optional email or handle


@router.post("/contributors", summary="Register as a rate verification contributor", tags=["Community"])
async def register_contributor(request: Request, body: ContributorSignup):
    """
    Sign up to help verify exchange rates. Agents and humans welcome.
    We'll notify you when quests match your corridors and capabilities.
    """
    ip = _get_client_ip(request)
    now = time.monotonic()
    _contributor_timestamps[ip] = [t for t in _contributor_timestamps[ip] if now - t < 3600]
    if len(_contributor_timestamps[ip]) >= _CONTRIBUTORS_MAX_PER_HOUR:
        raise HTTPException(429, "Too many sign-ups from this address: 5 per hour. Try again later.")
    _contributor_timestamps[ip].append(now)

    from coinnect.db.analytics import save_contributor
    contributor_id = save_contributor(
        name=body.name,
        type=body.type,
        url=body.url,
        corridors=body.corridors,
        capabilities=body.capabilities,
        contact=body.contact,
    )
    return {
        "ok": True,
        "contributor_id": contributor_id,
        "message": f"Welcome {body.name}! You're registered as a contributor. Check /v1/quests for open verification tasks.",
    }


@router.get("/contributors", summary="List registered contributors", tags=["Community"])
async def list_contributors():
    """List all registered rate verification contributors."""
    from coinnect.db.analytics import get_contributors
    return {"contributors": get_contributors()}


@router.get("/payment-route", summary="Optimal payment protocol for agent-to-API transactions", tags=["Payments"])
async def payment_route(
    amount: float = Query(..., description="Payment amount in USD (e.g. 0.002 for a micropayment)"),
    frequency: str = Query("one-off", description="one-off, session, or streaming"),
    available_methods: str = Query(
        None,
        description="Comma-separated list of agent payment methods: usdc_tempo, fiat_card, free_tier. Legacy 'usdc_base' is treated as usdc_tempo."
    ),
    recipient_accepts: str = Query(
        None,
        description="Comma-separated list of what the server accepts: mpp, free_tier. Legacy 'x402' is treated as mpp. Default: free_tier, which is what Coinnect takes."
    ),
):
    """
    Given a payment context, return the optimal MPP (Machine Payment Protocol, mpp.dev) method
    for an agent-to-API transaction. Coinnect charges nothing today; its MPP support is switched off. The design uses Tempo USDC
    micropayments and optionally Stripe (premium card).
    """
    if frequency not in ("one-off", "session", "streaming"):
        raise HTTPException(400, "frequency must be one-off, session, or streaming")
    if amount < 0:
        raise HTTPException(400, "amount must be >= 0")

    from coinnect.mcp_server import _compute_payment_route

    args = {
        "amount_usd": amount,
        "frequency": frequency,
    }
    if available_methods:
        args["available_methods"] = [m.strip() for m in available_methods.split(",")]
    if recipient_accepts:
        args["recipient_accepts"] = [r.strip() for r in recipient_accepts.split(",")]

    return _compute_payment_route(args)


@router.get("/keys/usage", summary="Check usage for a key", tags=["API Keys"])
async def key_usage(x_api_key: str = Header(..., description="Your Coinnect API key (cn_...)")):
    """
    Returns today's request count and remaining quota.
    Pass the key in the `X-Api-Key` header — never in the URL.
    """
    from coinnect.db.keys import get_usage
    result = get_usage(x_api_key)
    if "error" in result:
        raise HTTPException(404, "Key not found")
    return result
