"""
Coinnect API — entry point
"""

import asyncio
import ctypes
import gc
import html
import json
import logging
import multiprocessing
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from coinnect import removed
from coinnect import REFRESH_INTERVAL_S
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse

from coinnect.api.routes import router
from coinnect.api.admin_routes import admin_router, suggest_router
from coinnect.db.history import init_db, record_snapshot, compact_history, TRACKED_CORRIDORS
from coinnect.db.keys import init_keys_db
from coinnect.db.analytics import init_analytics_db
from coinnect.db import visits
from coinnect.net import client_ip
from coinnect.seo_pages import (
    UMAMI_TAG,
    render_corridor_page, render_country_page, render_niche_page, generate_sitemap_xml,
    generate_exchange_page, generate_exchanges_directory, resolve_country_corridor,
    render_report_page, render_alerts_page, parse_amount, format_amount,
    TOP_CORRIDORS, COUNTRY_CODES, COUNTRY_DATA, CURRENCY_NAMES, _cache_get, _cache_set,
)

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"
DOCS_DIR = Path(__file__).parent.parent.parent / "docs"


def _benign_asyncio_exception_handler(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    """Demote uvloop's "Future exception was never retrieved" / ConnectionResetError noise.

    Outbound HTTPS calls to flaky forex/exchange adapters sometimes get reset
    mid-TLS-handshake; uvloop's SSLProtocol sets the exception on an internal
    waiter Future nobody awaits (single frame inside uvloop/sslproto.pyx, no app
    code involved). asyncio's default handler logs that via the 'asyncio' logger
    at ERROR, which Sentry's logging integration reports as a real bug.
    Anything else still goes to the default handler.
    """
    exc = context.get("exception")
    if context.get("message") == "Future exception was never retrieved" and isinstance(
        exc, ConnectionResetError
    ):
        logger.warning(
            "asyncio: handshake TLS saliente reseteado (benigno): %r", context.get("future")
        )
        return
    loop.default_exception_handler(context)


# ── Global edge store + quote cache ────────────────────────────────────────
_edges_store: dict = {"edges": [], "ts": 0.0}
_quote_cache: dict[str, dict] = {}


def get_cached_edges() -> list:
    """Return edges from the last background refresh (instant, no network calls)."""
    return _edges_store["edges"]


def get_edges_snapshot() -> dict:
    """Edges and their timestamp, consistent with each other: the refresher swaps the whole dict."""
    return _edges_store


def quote_cache_key(from_c: str, to_c: str, amount: float) -> str:
    return f"{from_c}-{to_c}-{float(amount)}"


def _release_memory() -> None:
    """Hand freed refresh garbage back to the OS instead of letting RSS ratchet up."""
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass  # not glibc


# ── Background rate refresh ─────────────────────────────────────────────────

async def _or_empty(call) -> list:
    """The exchanges as a group: each one already fails alone, this keeps the group from stopping the others."""
    try:
        return await call
    except Exception as e:
        logger.warning(f"exchange group failed: {type(e).__name__}")
        return []


async def _refresh_once(force: bool = False) -> int:
    """Refresh all exchange edges, store history snapshots. Returns edge count."""
    from coinnect.exchanges.ccxt_adapter import get_all_edges
    from coinnect.exchanges.wise_adapter import get_wise_edges, get_traditional_edges
    from coinnect.exchanges.yellowcard_adapter import get_yellowcard_edges
    from coinnect.exchanges.remittance_adapter import get_remittance_edges
    from coinnect.exchanges.direct_api_adapter import (
        get_bitso_edges, get_coingecko_edges,
        get_frankfurter_edges, get_currencyapi_edges,
        get_bluelytics_edges, get_criptoya_edges, get_criptoya_pairs_edges,
        get_ambito_edges,
        get_bcb_edges, get_banxico_edges, get_trm_edges,
        get_yadio_edges, get_valr_edges,
        get_wazirx_edges, get_satoshitango_edges, get_floatrates_edges,
        get_binance_p2p_edges,
        get_nrb_edges, get_nbp_edges, get_cnb_edges,
        get_nbu_edges, get_nbg_edges, get_boi_edges, get_bnr_edges,
        # get_cbr_edges removed — sanctioned country
        # cryptocompare and the four website calculators retired 2026-12-24: reasons in source_health.PAUSED
        get_uphold_edges,
        get_coinbase_edges, get_gemini_edges, get_bithumb_edges,
        get_bitflyer_edges, get_independentreserve_edges,
        get_banguat_edges, get_bcrp_edges,
        get_coinpaprika_edges, get_coinlore_edges,
    )
    from coinnect.exchanges.new_sources import (
        get_frankfurter_central_bank_edges, get_mercado_bitcoin_edges, get_bank_of_canada_edges,
        get_criptoya_regional_edges, get_coinsph_edges, get_bitso_extra_edges,
    )
    from coinnect.exchanges.dex_adapter import get_dex_edges
    from coinnect.routing.engine import build_raw_and_public_quote

    from coinnect import base_rates, removed, source_health
    from coinnect.exchanges import ccxt_adapter, dex_adapter as dex, direct_api_adapter as da
    from coinnect.exchanges import new_sources as ns

    # once, before the estimate adapters and the guard all ask for it at the same time
    await base_rates.usd_rates()

    cycle = source_health.Cycle()
    w = cycle.watch

    def new(name, call, key, ttl):
        return w(name, call, ns._cache[key], ttl, flag=("COINNECT_NEW_SOURCES", ns.enabled()))

    (
        crypto_edges, wise_edges, trad_edges, yc_edges, remit_edges,
        bitso_edges, cg_edges,
        frank_edges, curapi_edges,         bluelytics_edges, criptoya_edges, criptoya_pairs_edges,
        ambito_edges,
        bcb_edges, banxico_edges, trm_edges,
        yadio_edges, valr_edges,
        wazirx_edges, satoshitango_edges, floatrates_edges,
        binance_p2p_edges,
        nrb_edges, nbp_edges, cnb_edges,
        nbu_edges, nbg_edges, boi_edges, bnr_edges,
        uphold_edges,
        coinbase_edges, gemini_edges, bithumb_edges,
        bitflyer_edges, independentreserve_edges,
        banguat_edges, bcrp_edges,
        coinpaprika_edges, coinlore_edges,
        new_cb_edges, new_mb_edges, new_boc_edges,
        new_cy_edges, new_cp_edges, new_bx_edges,
        dex_edges,
    ) = await asyncio.gather(
        _or_empty(get_all_edges(force_refresh=force)),
        w("Wise", get_wise_edges()),
        w("Traditional estimates", get_traditional_edges()),
        w("Yellow Card", get_yellowcard_edges()),
        w("Remittance estimates", get_remittance_edges()),
        w("Bitso", get_bitso_edges(), da._bitso_cache, da.BITSO_TTL),
        w("CoinGecko (market)", get_coingecko_edges(), da._coingecko_cache, da.COINGECKO_TTL),
        w("Frankfurter", get_frankfurter_edges(), da._frankfurter_cache, da.FRANKFURTER_TTL),
        w("CurrencyAPI", get_currencyapi_edges(), da._currencyapi_cache, da.CURRENCYAPI_TTL),
        w("Bluelytics (AR)", get_bluelytics_edges(), da._bluelytics_cache, da.BLUELYTICS_TTL),
        w("CriptoYa", get_criptoya_edges(), da._criptoya_cache, da.CRIPTOYA_TTL),
        w("CriptoYa extra pairs", get_criptoya_pairs_edges(), da._criptoya_pairs_cache, da.CRIPTOYA_TTL),
        w("Ambito informal (AR)", get_ambito_edges(), da._ambito_cache, da.AMBITO_TTL),
        w("BCB PTAX (BR)", get_bcb_edges(), da._bcb_cache, da.BCB_TTL),
        w("Banxico (MX)", get_banxico_edges(), da._banxico_cache, da.BANXICO_TTL, needs="BMX_TOKEN"),
        w("TRM (CO)", get_trm_edges(), da._trm_cache, da.TRM_TTL),
        w("Yadio (P2P)", get_yadio_edges(), da._yadio_cache, da.YADIO_TTL),
        w("VALR", get_valr_edges(), da._valr_cache, da.VALR_TTL),
        w("WazirX", get_wazirx_edges(), da._wazirx_cache, da.WAZIRX_TTL),
        w("SatoshiTango", get_satoshitango_edges(), da._satoshitango_cache, da.SATOSHITANGO_TTL),
        w("FloatRates", get_floatrates_edges(), da._floatrates_cache, da.FLOATRATES_TTL),
        w("Binance P2P (live)", get_binance_p2p_edges(), da._binance_p2p_cache, da.BINANCE_P2P_TTL),
        w("NRB (NP)", get_nrb_edges(), da._nrb_cache, da.NRB_TTL),
        w("NBP (PL)", get_nbp_edges(), da._nbp_cache, da.NBP_TTL),
        w("CNB (CZ)", get_cnb_edges(), da._cnb_cache, da.CNB_TTL),
        w("NBU (UA)", get_nbu_edges(), da._nbu_cache, da.NBU_TTL),
        w("NBG (GE)", get_nbg_edges(), da._nbg_cache, da.NBG_TTL),
        w("BOI (IL)", get_boi_edges(), da._boi_cache, da.BOI_TTL),
        w("BNR (RO)", get_bnr_edges(), da._bnr_cache, da.BNR_TTL),
        # get_cbr_edges() removed — sanctioned country
        w("Uphold", get_uphold_edges(), da._uphold_cache, da.UPHOLD_TTL),
        w("Coinbase", get_coinbase_edges(), da._coinbase_cache, da.COINBASE_TTL),
        w("Gemini", get_gemini_edges(), da._gemini_cache, da.GEMINI_TTL),
        w("Bithumb", get_bithumb_edges(), da._bithumb_cache, da.BITHUMB_TTL),
        w("bitFlyer", get_bitflyer_edges(), da._bitflyer_cache, da.BITFLYER_TTL),
        w("IndependentReserve", get_independentreserve_edges(),
          da._independentreserve_cache, da.INDEPENDENTRESERVE_TTL),
        w("Banguat (GT)", get_banguat_edges(), da._banguat_cache, da.BCB_TTL),
        w("BCRP (PE)", get_bcrp_edges(), da._bcrp_cache, da.BCB_TTL),
        w("CoinPaprika", get_coinpaprika_edges(), da._coinpaprika_cache, da.COINPAPRIKA_TTL),
        w("CoinLore", get_coinlore_edges(), da._coinlore_cache, da.COINLORE_TTL),
        new("Frankfurter (central banks)", get_frankfurter_central_bank_edges(), "frankfurter", ns.TTL),
        new("Mercado Bitcoin (BR)", get_mercado_bitcoin_edges(), "mercado", ns.MERCADO_TTL),
        new("Bank of Canada (CA)", get_bank_of_canada_edges(), "boc", ns.TTL),
        new("CriptoYa (regional)", get_criptoya_regional_edges(), "criptoya", ns.MERCADO_TTL),
        new("Coins.ph (PH)", get_coinsph_edges(), "coinsph", ns.MERCADO_TTL),
        new("Bitso (extra books)", get_bitso_extra_edges(), "bitso", ns.MERCADO_TTL),
        w("DEX quotes", get_dex_edges(), dex._cache, dex.TTL, flag=("COINNECT_DEX", dex.enabled())),
    )
    for name in ccxt_adapter.SUPPORTED_EXCHANGES:
        cycle.observe(name.capitalize(), [e for e in crypto_edges if e.via == name.capitalize()])
    cycle.save()
    all_edges = (
        crypto_edges + wise_edges + trad_edges + yc_edges + remit_edges
        + bitso_edges + cg_edges
        + frank_edges + curapi_edges
        + bluelytics_edges + criptoya_edges + criptoya_pairs_edges
        + ambito_edges
        + bcb_edges + banxico_edges + trm_edges
        + yadio_edges + valr_edges
        + wazirx_edges + satoshitango_edges + floatrates_edges
        + binance_p2p_edges
        + nrb_edges + nbp_edges + cnb_edges
        + nbu_edges + nbg_edges + boi_edges + bnr_edges
        + uphold_edges
        + coinbase_edges + gemini_edges + bithumb_edges
        + bitflyer_edges + independentreserve_edges
        + banguat_edges + bcrp_edges
        + coinpaprika_edges + coinlore_edges
        + new_cb_edges + new_mb_edges + new_boc_edges
        + new_cy_edges + new_cp_edges + new_bx_edges
        + dex_edges
    )

    # the last word on removed companies, whichever feed carried the price
    all_edges = removed.keep_edges(all_edges)

    if not all_edges:
        logger.warning("Refresh returned 0 edges")
        return 0

    # Drop impossible rates (ticker collisions such as HTX "MNT" = Mantle) and
    # record which providers answered, so stale ones stay visible.
    from coinnect import freshness, sanity
    all_edges, dropped = sanity.filter_insane(all_edges, await sanity.reference_usd_rates())
    # DEX legs are quotes taken at two sizes, never executed: they are estimates, said as such on the page
    est_edges = remit_edges + trad_edges + dex_edges
    est_ids = {id(e) for e in est_edges}
    live_vias = {e.via for e in all_edges if id(e) not in est_ids}
    freshness.record(all_edges, {e.via for e in est_edges} - live_vias, dropped)

    # Store edges globally for instant access by quote endpoint
    global _edges_store
    _edges_store = {"edges": all_edges, "ts": time.monotonic()}

    await _record_tracked_corridors(all_edges)

    return len(all_edges)


async def _record_tracked_corridors(all_edges: list) -> None:
    """Record history snapshots and pre-compute the public quote per tracked corridor.

    Snapshots store the PUBLIC routes (what users are offered), never reference
    providers such as Banxico at 0%. Rows recorded before this change used the
    raw quote, so their best_via can name a reference source: that is a known
    discontinuity in the series.
    """
    from coinnect.routing.engine import build_raw_and_public_quote

    for from_c, to_c, amount in TRACKED_CORRIDORS:
        try:
            _raw, public, _ = build_raw_and_public_quote(all_edges, from_c, to_c, amount)
            if public.routes:
                await record_snapshot(from_c, to_c, amount, public.routes)
                _quote_cache[quote_cache_key(from_c, to_c, amount)] = {
                    "result": public,
                    "ts": time.monotonic(),
                }
        except Exception as e:
            logger.debug(f"Snapshot failed {from_c}→{to_c}: {e}")


async def _refresh_loop() -> None:
    """Refresh rates every REFRESH_INTERVAL_S; compact history daily and regenerate quests hourly."""
    last_compaction = 0.0
    last_quests = time.monotonic()
    while True:
        try:
            count = await _refresh_once(force=True)
            logger.info(f"Rate refresh: {count} edges loaded")
            try:
                from coinnect import alerts
                await alerts.deliver(get_cached_edges())
            except Exception as e:
                logger.warning(f"Rate alerts failed: {e}")
        except Exception as e:
            logger.error(f"Rate refresh failed: {e}")
        _release_memory()

        if time.monotonic() - last_compaction >= 86400 or last_compaction == 0.0:
            last_compaction = time.monotonic()
            try:
                removed = compact_history()
                logger.info(f"History compacted: {removed} rows archived")
                visits.prune()
            except Exception as e:
                logger.error(f"History compaction failed: {e}")

        if time.monotonic() - last_quests >= 3600:
            last_quests = time.monotonic()
            try:
                from coinnect.db.analytics import generate_quests
                created = generate_quests()
                if created:
                    logger.info(f"Generated {created} new quests")
            except Exception as e:
                logger.error(f"Quest generation failed: {e}")

        await asyncio.sleep(REFRESH_INTERVAL_S)


class _Refresher:
    """Runs the refresh loop on its own thread and event loop.

    Fetching and parsing rates is CPU-heavy; on the API's loop every burst froze all
    in-flight requests. Run a single uvicorn worker: each process has its own refresher,
    so more workers would multiply upstream calls and snapshot rows.
    """

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._thread = threading.Thread(target=self._run, name="coinnect-refresh", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _run(self) -> None:
        asyncio.run(self._main())

    async def _main(self) -> None:
        from coinnect.exchanges.ccxt_adapter import shutdown_reapers
        self._loop = asyncio.get_running_loop()
        self._loop.set_exception_handler(_benign_asyncio_exception_handler)
        self._task = asyncio.current_task()
        try:
            await _refresh_loop()
        except asyncio.CancelledError:
            pass
        finally:
            await shutdown_reapers()

    def stop(self) -> None:
        if self._thread.is_alive() and self._loop and self._task:
            self._loop.call_soon_threadsafe(self._task.cancel)
            self._thread.join(timeout=10)


@asynccontextmanager
async def lifespan(app: FastAPI):
    asyncio.get_running_loop().set_exception_handler(_benign_asyncio_exception_handler)
    init_db()
    init_keys_db()
    init_analytics_db()
    visits.init()
    visits.prune()
    if multiprocessing.parent_process() is not None:
        logger.warning("Running under multiple uvicorn workers: each one refreshes rates and writes snapshots")
    refresher = _Refresher()
    refresher.start()
    logger.info(f"Coinnect started — background refresh active ({REFRESH_INTERVAL_S // 60} min interval)")
    yield
    refresher.stop()


# ── App ─────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Coinnect API",
    description=(
        "The open map for global money.\n\n"
        "Finds the cheapest path between any two currencies — "
        "across traditional remittance, crypto exchanges, and P2P platforms.\n\n"
        "**Our mission is to map the money rails of the internet.** No affiliate fees. No custody. Free. Open. For humans & bots.\n\n"
        "**For AI agents:** call `/v1/quote` as a tool with `from`, `to`, and `amount` parameters. "
        "Or use the MCP server (`python -m coinnect.mcp_server`) for Claude/MCP-compatible agents.\n\n"
        "Rate limits: 20 req/day / 50/hr anonymous (beta) · 1,000/day free key · "
        "5,000/day agent key · see coinnect.bot/#api"
    ),
    version="2026.11.02.2",
    contact={"name": "Coinnect", "url": "https://coinnect.bot"},
    license_info={"name": "MIT"},
    docs_url=None,  # custom /docs below: adds canonical + description for discoverability
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://coinnect.bot", "http://localhost:8100"],
    allow_methods=["GET", "POST", "HEAD"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def bad_input(request: Request, exc: RequestValidationError) -> JSONResponse:
    """422 without the caller's own value: a NaN in it cannot be written back as JSON and became a 500."""
    return JSONResponse({"detail": [{k: e[k] for k in ("type", "loc", "msg")} for e in exc.errors()]}, status_code=422)


# MPP (Machine Payment Protocol) middleware — Tempo USDC + Stripe cards
from coinnect.mpp_middleware import MPPMiddleware
app.add_middleware(MPPMiddleware)


GA4_SNIPPET = """<script>
if(!localStorage.getItem('ga_optout')){
  var s=document.createElement('script');s.async=true;
  s.src='https://www.googletagmanager.com/gtag/js?id=G-CKBJHEVM2X';
  document.head.appendChild(s);
  window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}
  window.gtag=gtag;gtag('js',new Date());gtag('config','G-CKBJHEVM2X');
}
</script></head>"""


@app.middleware("http")
async def inject_ga4(request: Request, call_next):
    """Inject GA4 tracking into all server-rendered HTML pages."""
    response = await call_next(request)
    if (response.headers.get("content-type", "").startswith("text/html")
        and hasattr(response, "body")):
        try:
            body = response.body.decode("utf-8")
            if "</head>" in body and "googletagmanager" not in body:
                body = body.replace("</head>", GA4_SNIPPET)
                from fastapi.responses import HTMLResponse
                return HTMLResponse(content=body, status_code=response.status_code,
                                    headers=dict(response.headers))
        except Exception:
            pass
    return response


_visit_tasks: set = set()


@app.middleware("http")
async def count_page_views(request: Request, call_next):
    """First-party page-view counter (coinnect.db.visits): no cookie, no IP stored."""
    response = await call_next(request)
    try:
        if request.method == "GET" and response.status_code == 200 and visits.counts_as_page(request.url.path):
            h = request.headers
            # Fire-and-forget on purpose: counting must never slow or fail a page. The task is kept in a
            # set until it ends so it cannot be collected early; a lost row on shutdown is acceptable.
            fut = asyncio.get_running_loop().run_in_executor(
                None, visits.record, client_ip(request), h.get("user-agent", ""), h.get("cf-ipcountry"),
                h.get("referer"), request.url.path)
            _visit_tasks.add(fut)
            fut.add_done_callback(_visit_tasks.discard)
    except Exception:
        pass
    return response


@app.middleware("http")
async def handle_head_requests(request: Request, call_next):
    """Convert HEAD requests to GET — UptimeRobot and similar tools use HEAD."""
    if request.method == "HEAD":
        request._method = "GET"
        request.scope["method"] = "GET"
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    # Pentest 2026-04-06: HSTS belt-and-braces. Cloudflare currently returns
    # `max-age=0` (HSTS disabled) which actively unpins prior HSTS state and
    # leaves a TLS-stripping window for first-time visitors. Set it here so
    # the origin enforces it regardless of what the edge sends.
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com https://www.googletagmanager.com https://static.cloudflareinsights.com https://stats.ndns.club; "
        "connect-src 'self' https://stats.ndns.club https://www.google-analytics.com https://region1.google-analytics.com https://cloudflareinsights.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: https://api.qrserver.com https://www.google.com https://*.gstatic.com; "
        "frame-ancestors 'none'"
    )
    if "Via" in response.headers:
        del response.headers["Via"]
    return response


app.include_router(router)
app.include_router(admin_router, include_in_schema=False)
app.include_router(suggest_router)
from coinnect.mcp_http import router as mcp_http_router
app.include_router(mcp_http_router)


# Official MCP Registry domain verification (public half of the ed25519 key; the private
# half stays outside the repo).
MCP_REGISTRY_AUTH = "v=MCPv1; k=ed25519; p=KVwMIMvomdBKZNvBt24TrfV7kdkRFh8AkMIzgLMeMdc="


@app.get("/.well-known/mcp-registry-auth", response_class=PlainTextResponse, include_in_schema=False)
async def mcp_registry_auth():
    return MCP_REGISTRY_AUTH
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


SITE_LANGS = ("en", "es", "pt", "fr", "ar", "hi", "bn", "id", "ja", "de", "tl", "vi", "th", "sw", "ur", "zh-CN", "zh-TW")
_META_ES = ("Coinnect: el mapa abierto y gratuito del dinero global",
            "Encuentra el mejor tipo de cambio para mover dinero a cualquier lugar. API gratis para personas y agentes de IA. Sin comisiones de afiliados.")


def _home_for_lang(lang: str) -> str:
    """home.html with lang, dir, canonical, title and description of ``lang`` (the page text itself is set by site.js)."""
    import html as _html
    import json as _json
    import re as _re
    page = (STATIC_DIR / "home.html").read_text(encoding="utf-8")
    title = desc = None
    if lang == "es":
        title, desc = _META_ES
    else:
        f = STATIC_DIR / "i18n" / "site" / f"{lang}.js"
        if f.is_file():
            m = _re.search(r"=\s*(\{.*\});", f.read_text(encoding="utf-8"), _re.S)
            try:
                d = _json.loads(m.group(1)) if m else {}
                title, desc = d.get("meta_title"), d.get("meta_desc")
            except ValueError:
                title = desc = None  # a damaged bundle must not break the page: English title
    page = page.replace('<html lang="en"', f'<html lang="{lang}"' + (' dir="rtl"' if lang in ("ar", "ur") else ""), 1)
    page = page.replace('<link rel="canonical" href="https://coinnect.bot/">', f'<link rel="canonical" href="https://coinnect.bot/?lang={lang}">', 1)
    if title:
        page = _re.sub(r"<title>.*?</title>", lambda _m: f"<title>{_html.escape(title)}</title>", page, count=1)
        page = _re.sub(r'(<meta name="description" content=")[^"]*', lambda _m: _m.group(1) + _html.escape(desc or "", quote=True), page, count=1)
    return page


@app.get("/", include_in_schema=False)
async def root(lang: str | None = None):
    if lang and lang != "en" and lang in SITE_LANGS:
        return HTMLResponse(_home_for_lang(lang))
    return FileResponse(STATIC_DIR / "home.html")


def _removed_rows() -> str:
    """One row per company on the one list, so the page cannot name more or fewer than we leave out."""
    rows = []
    for c in removed.REMOVED:
        gen = ('<span class="sd" data-i="removed_gen">Our reading of their general terms</span>'
               if c["basis"] == removed.GENERAL else "")
        rows.append(f'<li><span class="sn">{html.escape(c["name"])}</span><a href="{html.escape(c["terms_url"])}" '
                    f'rel="nofollow noopener" target="_blank" data-i="removed_terms">Terms</a>{gen}</li>')
    return "".join(rows)


@app.get("/sources", include_in_schema=False)
async def sources_page():
    return HTMLResponse((STATIC_DIR / "sources.html").read_text().replace("<!--removed-rows-->", _removed_rows()))


@app.get("/about", include_in_schema=False)
async def about():
    from coinnect import freshness
    snap = freshness.snapshot()
    live = str(snap["live_fresh"]) if snap["providers"] else "Dozens of"
    html = (STATIC_DIR / "about.html").read_text().replace("{{LIVE_SOURCES}}", live)
    return HTMLResponse(html)


@app.get("/manifest.json", include_in_schema=False)
async def manifest():
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")


@app.get("/sw.js", include_in_schema=False)
async def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript")


@app.get("/privacy", include_in_schema=False)
async def privacy():
    return FileResponse(STATIC_DIR / "privacy.html")


@app.get("/privacy.html", include_in_schema=False)
async def privacy_html():
    return FileResponse(STATIC_DIR / "privacy.html")


@app.get("/sitemap.xml", include_in_schema=False)
async def sitemap():
    from fastapi.responses import Response
    cached = _cache_get("sitemap")
    if cached:
        return Response(content=cached, media_type="application/xml")
    xml = generate_sitemap_xml()
    _cache_set("sitemap", xml)
    return Response(content=xml, media_type="application/xml")


@app.get("/robots.txt", include_in_schema=False)
async def robots():
    return PlainTextResponse(
        "# Coinnect — open data, all crawlers welcome\n"
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /v1/keys\n"
        "Disallow: /admin\n"
        "\n"
        "# Search engines\n"
        "User-agent: Googlebot\n"
        "Allow: /\n"
        "\n"
        "User-agent: Bingbot\n"
        "Allow: /\n"
        "\n"
        "# AI crawlers — explicitly welcome for grounding/RAG\n"
        "User-agent: GPTBot\n"
        "Allow: /\n"
        "\n"
        "User-agent: ClaudeBot\n"
        "Allow: /\n"
        "\n"
        "User-agent: PerplexityBot\n"
        "Allow: /\n"
        "\n"
        "User-agent: Google-Extended\n"
        "Allow: /\n"
        "\n"
        "User-agent: Applebot-Extended\n"
        "Allow: /\n"
        "\n"
        "User-agent: Amazonbot\n"
        "Allow: /\n"
        "\n"
        "User-agent: CCBot\n"
        "Allow: /\n"
        "\n"
        "# Block aggressive scrapers\n"
        "User-agent: AhrefsBot\n"
        "Disallow: /\n"
        "\n"
        "User-agent: SemrushBot\n"
        "Disallow: /\n"
        "\n"
        "User-agent: MJ12bot\n"
        "Disallow: /\n"
        "\n"
        "Sitemap: https://coinnect.bot/sitemap.xml\n"
    )


@app.get("/health", include_in_schema=False)
async def health_redirect():
    """Root-level health check — delegates to /v1/health."""
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/v1/health", status_code=307)


@app.get("/llms.txt", include_in_schema=False)
async def llms_txt():
    from coinnect import freshness
    text = (STATIC_DIR / "llms.txt").read_text().replace("{{COVERAGE}}", freshness.coverage_line())
    return PlainTextResponse(text)


@app.get("/.well-known/security.txt", include_in_schema=False)
async def security_txt():
    content = (
        "Contact: mailto:miguel@coinnect.bot\n"
        "Scope: https://coinnect.bot\n"
        "Policy: https://coinnect.bot/#api\n"
        "Preferred-Languages: en, es\n"
        "Expires: 2027-01-01T00:00:00Z\n"
    )
    return PlainTextResponse(content)


@app.get("/.well-known/ceiba.json", include_in_schema=False)
async def ceiba_manifest():
    import json
    p = Path(__file__).parent.parent.parent / "ceiba.json"
    return JSONResponse(json.loads(p.read_text()))


@app.get("/.well-known/agent", include_in_schema=False)
async def well_known_agent():
    agent_manifest = {
        "name": "Coinnect",
        "description": "Open protocol for global money routing. Finds the cheapest path between any two currencies — fiat, crypto, P2P.",
        "url": "https://coinnect.bot",
        "version": "2026.11.02.2",
        "license": "MIT",
        "contact": "miguel@coinnect.bot",
        "capabilities": {
            "protocols": ["REST/JSON", "MCP", "OpenAI Tool Use", "Anthropic Tool Use"],
            "authentication": [
                {"scheme": "anonymous", "rateLimit": "20/day"},
                {"scheme": "apiKey", "header": "Authorization", "registration": "/v1/keys", "rateLimit": "1000/day"},
                {"scheme": "quota", "note": "past a free quota the answer is HTTP 402 with a JSON body; no payment rail is live, nothing is charged"},
            ],
        },
        "services": [
            {
                "name": "Quote API",
                "endpoint": "/v1/quote",
                "method": "GET",
                "params": {"from": "currency code", "to": "currency code", "amount": "number"},
                "description": "Ranked routes for a currency transfer.",
            },
            {"name": "Corridors", "endpoint": "/v1/corridors", "method": "GET"},
            {"name": "Exchanges", "endpoint": "/v1/exchanges", "method": "GET"},
            {"name": "History", "endpoint": "/v1/history", "method": "GET"},
            {"name": "Health", "endpoint": "/v1/health", "method": "GET"},
            {"name": "Daily Snapshot", "endpoint": "/v1/snapshot/daily", "method": "GET", "license": "CC-BY-4.0"},
        ],
        "mcp": {
            "command": "python -m coinnect.mcp_server",
            "tools": ["coinnect_quote", "coinnect_corridors", "coinnect_explain_route"],
        },
        "openapi": "https://coinnect.bot/docs",
    }
    from fastapi.responses import JSONResponse
    return JSONResponse(agent_manifest)


@app.get("/v1/openapi.json", include_in_schema=False)
async def v1_openapi_json():
    """Same schema as /openapi.json, under the /v1 prefix agents look for it."""
    from fastapi.responses import JSONResponse
    return JSONResponse(app.openapi())


@app.get("/.well-known/agent-card.json", include_in_schema=False)
@app.get("/.well-known/agent.json", include_in_schema=False)
async def well_known_agent_card():
    """A2A Agent Card — machine-readable agent capability descriptor."""
    return FileResponse(
        STATIC_DIR / ".well-known" / "agent-card.json",
        media_type="application/json",
    )


@app.get("/explore", include_in_schema=False)
async def explore_index():
    """Index page listing all SEO corridor and country pages."""
    from coinnect.seo_pages import TOP_CORRIDORS, COUNTRY_DATA
    corridors_html = "\n".join(
        f'<li><a href="/send/{fc.lower()}-to-{tc.lower()}">{fc} → {tc}</a></li>'
        for fc, tc in TOP_CORRIDORS
    )
    countries_html = "\n".join(
        f'<li><a href="/rates/{slug}">{data["name"]} ({", ".join(data.get("currencies",[]))})</a></li>'
        for slug, data in sorted(COUNTRY_DATA.items(), key=lambda x: x[1]["name"])
    )
    return HTMLResponse(f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Explore — All Corridors &amp; Countries | Coinnect</title>
<link rel="icon" type="image/svg+xml" href="/static/logo.svg">
<style>
body{{font-family:system-ui,sans-serif;max-width:800px;margin:2rem auto;padding:0 1rem;color:#111827;background:#f9fafb;line-height:1.6}}
a{{color:#0891b2;text-decoration:none}} a:hover{{text-decoration:underline}}
h1{{font-size:1.5rem;margin-bottom:.5rem}} h2{{font-size:1.1rem;margin-top:2rem;color:#6b7280}}
ul{{columns:2;column-gap:2rem;list-style:none;padding:0}} li{{padding:.25rem 0;font-size:.9rem}}
.back{{display:inline-block;margin-bottom:1rem;font-size:.85rem;color:#6b7280}}
</style></head><body>
<a href="/" class="back">← Back to Coinnect</a>
<h1>Explore All Routes</h1>
<p style="color:#6b7280;font-size:.9rem">30 corridors and 20 countries with live rate comparisons.</p>
<h2>Corridors</h2>
<ul>{corridors_html}</ul>
<h2>Countries</h2>
<ul>{countries_html}</ul>
<p style="margin-top:2rem;font-size:.75rem;color:#9ca3af">Data updates every 5 minutes · <a href="/v1/snapshot/meta">Open data API</a> · <a href="https://huggingface.co/datasets/coinnect-dev/coinnect-rates">Hugging Face</a></p>
</body></html>""")


@app.get("/get-listed", include_in_schema=False)
async def get_listed_page():
    """Page for providers who want to be listed on Coinnect."""
    return HTMLResponse("""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Get Listed on Coinnect</title>
<link rel="icon" type="image/svg+xml" href="/static/logo.svg">
<style>
body{font-family:system-ui,sans-serif;max-width:700px;margin:2rem auto;padding:0 1rem;color:#111827;background:#f9fafb;line-height:1.7}
a{color:#0891b2;text-decoration:none} a:hover{text-decoration:underline}
h1{font-size:1.5rem;margin-bottom:.25rem} h2{font-size:1.1rem;margin-top:2rem;color:#374151}
.back{display:inline-block;margin-bottom:1rem;font-size:.85rem;color:#6b7280}
.req{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:1.25rem;margin:.75rem 0}
.req h3{font-size:.95rem;margin:0 0 .5rem;color:#111827}
.req p{font-size:.85rem;color:#6b7280;margin:0}
.cta{display:inline-block;margin-top:1.5rem;background:#0891b2;color:#fff;padding:.75rem 1.5rem;border-radius:10px;font-weight:600;font-size:.9rem}
.cta:hover{background:#0e7490;text-decoration:none}
code{background:#f1f5f9;padding:.15rem .4rem;border-radius:4px;font-size:.85rem}
</style></head><body>
<a href="/" class="back">← Back to Coinnect</a>
<h1>Get Listed on Coinnect</h1>
<p style="color:#6b7280;font-size:.9rem">Coinnect compares live exchange, P2P and central-bank rates, plus remittance services estimated from published fees, to find the cheapest money transfer routes. Listing is free, neutral, and based on data — not partnerships.</p>

<h2>Requirements</h2>

<div class="req">
  <h3>1. Public pricing</h3>
  <p>Your fees and exchange rates must be publicly accessible without login. A pricing page URL or published API is required.</p>
</div>

<div class="req">
  <h3>2. Corridor data</h3>
  <p>Provide your supported currency pairs with: <code>from</code>, <code>to</code>, <code>min/max amount</code>, <code>payment methods</code>, and <code>estimated time</code>.</p>
</div>

<div class="req">
  <h3>3. Rate source (one of)</h3>
  <p><strong>Best:</strong> A public REST API returning live quotes (you get a "LIVE" badge).<br>
  <strong>Good:</strong> A public calculator page we can reference.<br>
  <strong>Minimum:</strong> Published fee tables (listed as "ESTIMATED").</p>
</div>

<div class="req">
  <h3>4. Regulated in at least one jurisdiction</h3>
  <p>No credible fraud or insolvency history. Providers must comply with applicable regulations in their operating jurisdictions.</p>
</div>

<h2>What you get</h2>
<ul style="font-size:.9rem;color:#374151">
  <li>Neutral ranking by cost — we never favor paying partners</li>
  <li>Visibility across 50+ SEO-optimized corridor pages</li>
  <li>Listed in our open dataset on <a href="https://huggingface.co/datasets/coinnect-dev/coinnect-rates">Hugging Face</a></li>
  <li>Discoverable by AI agents via MCP server and REST API</li>
  <li>Badge: LIVE (with API) or ESTIMATED (fee tables)</li>
</ul>

<h2>How rankings work</h2>
<p style="font-size:.9rem;color:#6b7280">Routes are ranked by total cost to the recipient (fees + exchange rate spread). We do not accept affiliate commissions, paid placements, or sponsored rankings. Ever. <a href="https://github.com/coinnect-dev/coinnect/blob/main/docs/LISTING_STANDARD.md">Full listing standard →</a></p>

<a href="mailto:miguel@coinnect.bot?subject=Get%20listed%20on%20Coinnect&body=Provider%20name:%0ACorridor(s):%0APricing%20page%20URL:%0AAPI%20docs%20(if%20available):" class="cta">Apply to get listed</a>
<p style="font-size:.8rem;color:#9ca3af;margin-top:.5rem">Or email miguel@coinnect.bot with your provider name, corridors, and pricing page URL.</p>

</body></html>""")


@app.get("/suggest", include_in_schema=False)
async def suggest_page():
    """Standalone page for suggesting and voting on corridors/providers."""
    return HTMLResponse("""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Suggest a Corridor or Provider | Coinnect</title>
  <meta name="description" content="Help Coinnect add the money routes you need. Suggest corridors and providers, vote on community requests.">
  <link rel="icon" type="image/svg+xml" href="/static/logo.svg">
  <style>
    *{box-sizing:border-box;margin:0;padding:0}
    body{font-family:system-ui,-apple-system,sans-serif;background:#f8fafc;color:#1a1a1a;line-height:1.6}
    @media(prefers-color-scheme:dark){
      body{background:#0f172a;color:#e2e8f0}
      .card{background:#1e293b;border-color:#334155}
      .topnav{background:rgba(15,23,42,.95);border-color:#334155}
      select,input{background:#0f172a;color:#e2e8f0;border-color:#475569}
      .sg-item{background:#1e293b;border-color:#334155}
      .vote-btn{border-color:#475569}
      .vote-btn:hover{border-color:#06b6d4;background:rgba(6,182,212,.1)}
      .submit-btn{background:#0891b2}
      .submit-btn:hover{background:#0e7490}
      .note-text{color:#94a3b8}
      .admin-note{background:rgba(245,158,11,.08);border-color:#92400e;color:#fbbf24}
      .api-note{background:#1e293b;border-color:#334155;color:#94a3b8}
      .status-msg{color:#67e8f9}
      h1,h2,.sg-name{color:#f1f5f9}
      .subtitle,.meta-text{color:#94a3b8}
    }

    .topnav{position:sticky;top:0;background:rgba(255,255,255,.95);backdrop-filter:blur(8px);
             border-bottom:1px solid #e2e8f0;display:flex;align-items:center;
             justify-content:space-between;padding:.75rem 1.5rem;z-index:100}
    .logo{display:flex;align-items:center;gap:.5rem;text-decoration:none;color:#1a1a1a;font-weight:700}
    @media(prefers-color-scheme:dark){.logo{color:#f1f5f9}}
    .back{text-decoration:none;color:#6b7280;font-size:.85rem;padding:.35rem .8rem;
           border:1px solid #e2e8f0;border-radius:8px;background:#fff}
    @media(prefers-color-scheme:dark){.back{background:#1e293b;border-color:#475569;color:#94a3b8}}
    .back:hover{color:#06b6d4;border-color:#06b6d4}

    .container{max-width:640px;margin:0 auto;padding:2rem 1rem 4rem}

    h1{font-size:1.5rem;font-weight:700;margin-bottom:.25rem}
    .subtitle{color:#6b7280;font-size:.9rem;margin-bottom:2rem}

    /* Form card */
    .card{background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:1.5rem;margin-bottom:2rem;
          box-shadow:0 1px 3px rgba(0,0,0,.04)}
    .form-row{display:flex;gap:.75rem;align-items:flex-end;flex-wrap:wrap;margin-bottom:1rem}
    .form-group{flex:1;min-width:120px}
    .form-group label{display:block;font-size:.7rem;text-transform:uppercase;letter-spacing:.05em;color:#6b7280;margin-bottom:.3rem;font-weight:600}
    select,input[type="text"]{width:100%;padding:.55rem .75rem;border:1px solid #d1d5db;border-radius:10px;
           font-size:.88rem;background:#fff;color:#1a1a1a;transition:border-color .15s}
    select:focus,input:focus{outline:none;border-color:#06b6d4;box-shadow:0 0 0 2px rgba(6,182,212,.15)}
    .arrow{color:#9ca3af;font-size:1.1rem;padding-bottom:.35rem;flex-shrink:0}
    .submit-btn{padding:.55rem 1.25rem;background:#06b6d4;color:#fff;border:none;border-radius:10px;
                font-size:.88rem;font-weight:600;cursor:pointer;transition:background .15s;white-space:nowrap}
    .submit-btn:hover{background:#0891b2}
    .submit-btn:disabled{opacity:.5;cursor:not-allowed}

    .match-hint{font-size:.8rem;color:#f59e0b;padding:.5rem .75rem;background:#fefce8;border:1px solid #fde68a;
                border-radius:8px;margin-bottom:1rem;display:none}
    @media(prefers-color-scheme:dark){.match-hint{background:rgba(245,158,11,.08);border-color:#92400e;color:#fbbf24}}
    .status-msg{font-size:.85rem;color:#06b6d4;margin-top:.5rem;min-height:1.3rem}

    /* Suggestions list */
    h2{font-size:1.1rem;font-weight:700;margin-bottom:.75rem;color:#374151}
    .sg-item{display:flex;gap:.75rem;align-items:flex-start;background:#fff;border:1px solid #e2e8f0;
             border-radius:12px;padding:.85rem 1rem;margin-bottom:.5rem;transition:border-color .15s}
    .sg-item:hover{border-color:#cbd5e1}
    .vote-btn{display:flex;flex-direction:column;align-items:center;gap:.15rem;flex-shrink:0;width:2.5rem;
              padding:.4rem 0;border-radius:8px;border:1px solid #e2e8f0;background:none;cursor:pointer;
              transition:all .15s}
    .vote-btn:hover{border-color:#06b6d4;background:rgba(6,182,212,.05)}
    .vote-btn .arrow-up{color:#9ca3af;font-size:.7rem;line-height:1;transition:color .15s}
    .vote-btn:hover .arrow-up{color:#06b6d4}
    .vote-btn .count{font-size:.9rem;font-weight:700;color:#374151;line-height:1}
    @media(prefers-color-scheme:dark){.vote-btn .count{color:#e2e8f0}}
    .vote-btn.voted{border-color:#06b6d4;background:rgba(6,182,212,.08)}
    .vote-btn.voted .arrow-up{color:#06b6d4}
    .sg-name{font-weight:600;font-size:.9rem;color:#1a1a1a}
    .note-text{font-size:.78rem;color:#6b7280;margin-top:.15rem}
    .admin-note{margin-top:.4rem;font-size:.78rem;color:#b45309;background:#fffbeb;border:1px solid #fde68a;
                border-radius:6px;padding:.3rem .6rem;display:flex;align-items:flex-start;gap:.4rem}

    /* Status badges */
    .badge{display:inline-block;font-size:.65rem;font-weight:700;padding:.15rem .5rem;border-radius:999px;
           text-transform:uppercase;letter-spacing:.03em;margin-left:.4rem;vertical-align:middle}
    .badge-open{background:#f3f4f6;color:#6b7280}
    .badge-considering{background:#dbeafe;color:#1d4ed8}
    .badge-integrated{background:#d1fae5;color:#059669}
    .badge-needs-api{background:#fef3c7;color:#b45309}
    .badge-accepted{background:#d1fae5;color:#059669}
    .badge-rejected{background:#fee2e2;color:#dc2626}
    @media(prefers-color-scheme:dark){
      .badge-open{background:#374151;color:#9ca3af}
      .badge-considering{background:rgba(59,130,246,.15);color:#60a5fa}
      .badge-integrated{background:rgba(16,185,129,.15);color:#34d399}
      .badge-needs-api{background:rgba(245,158,11,.15);color:#fbbf24}
      .badge-accepted{background:rgba(16,185,129,.15);color:#34d399}
      .badge-rejected{background:rgba(239,68,68,.15);color:#f87171}
    }

    .api-note{margin-top:2rem;font-size:.78rem;color:#9ca3af;background:#f8fafc;border:1px solid #e2e8f0;
              border-radius:10px;padding:.85rem 1rem}
    .api-note code{background:#e2e8f0;padding:.15rem .4rem;border-radius:4px;font-size:.8rem}
    @media(prefers-color-scheme:dark){.api-note code{background:#334155}}
    .meta-text{font-size:.75rem;color:#9ca3af;margin-top:1.5rem;text-align:center}
    .meta-text a{color:#06b6d4;text-decoration:none}

    .empty-state{text-align:center;padding:2rem;color:#9ca3af;font-size:.85rem}

    @media(max-width:480px){
      .form-row{flex-direction:column;align-items:stretch}
      .arrow{text-align:center;padding:0;margin:-.25rem 0}
      .submit-btn{width:100%}
    }
  </style>
</head>
<body>
  <nav class="topnav">
    <a href="/" class="logo">
      <svg width="24" height="24" viewBox="0 0 44 44" xmlns="http://www.w3.org/2000/svg"><circle cx="16" cy="22" r="11" fill="none" stroke="#06b6d4" stroke-width="2.5"/><circle cx="28" cy="22" r="11" fill="none" stroke="#06b6d4" stroke-width="2.5"/><path d="M8 22 L36 22" stroke="#06b6d4" stroke-width="2" stroke-linecap="round"/><path d="M32 18 L36 22 L32 26" fill="none" stroke="#06b6d4" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><circle cx="8" cy="22" r="2" fill="#06b6d4"/></svg>
      Coinnect
    </a>
    <a href="/" class="back">&larr; Back to Coinnect</a>
  </nav>

  <div class="container">
    <h1>Suggest a Corridor or Provider</h1>
    <p class="subtitle">Help us add the routes you need.</p>

    <!-- Submit form -->
    <div class="card">
      <div class="form-row">
        <div class="form-group">
          <label>From</label>
          <select id="sgFrom">
            <option value="">(any)</option>
            <optgroup label="Crypto">
              <option value="BTC">BTC &mdash; Bitcoin</option>
              <option value="ETH">ETH &mdash; Ethereum</option>
              <option value="USDC">USDC &mdash; USD Coin</option>
              <option value="USDT">USDT &mdash; Tether</option>
            </optgroup>
            <optgroup label="Major Fiat">
              <option value="USD">USD &mdash; US Dollar</option>
              <option value="EUR">EUR &mdash; Euro</option>
              <option value="GBP">GBP &mdash; Pound</option>
              <option value="CAD">CAD &mdash; Canadian Dollar</option>
              <option value="AUD">AUD &mdash; Australian Dollar</option>
              <option value="JPY">JPY &mdash; Japanese Yen</option>
              <option value="CHF">CHF &mdash; Swiss Franc</option>
            </optgroup>
            <optgroup label="Latin America">
              <option value="MXN">MXN &mdash; Mexican Peso</option>
              <option value="BRL">BRL &mdash; Brazilian Real</option>
              <option value="COP">COP &mdash; Colombian Peso</option>
              <option value="ARS">ARS &mdash; Argentine Peso</option>
              <option value="PEN">PEN &mdash; Peruvian Sol</option>
              <option value="CLP">CLP &mdash; Chilean Peso</option>
              <option value="PYG">PYG &mdash; Paraguayan Guaraní 🇵🇾</option>
              <option value="UYU">UYU &mdash; Uruguayan Peso 🇺🇾</option>
              <option value="VES">VES &mdash; Venezuelan Bolivar</option>
            </optgroup>
            <optgroup label="Asia">
              <option value="INR">INR &mdash; Indian Rupee</option>
              <option value="PHP">PHP &mdash; Philippine Peso</option>
              <option value="THB">THB &mdash; Thai Baht</option>
              <option value="IDR">IDR &mdash; Indonesian Rupiah</option>
              <option value="VND">VND &mdash; Vietnamese Dong</option>
              <option value="PKR">PKR &mdash; Pakistani Rupee</option>
              <option value="BDT">BDT &mdash; Bangladeshi Taka</option>
            </optgroup>
            <optgroup label="Africa">
              <option value="NGN">NGN &mdash; Nigerian Naira</option>
              <option value="KES">KES &mdash; Kenyan Shilling</option>
              <option value="GHS">GHS &mdash; Ghanaian Cedi</option>
              <option value="ZAR">ZAR &mdash; South African Rand</option>
            </optgroup>
            <optgroup label="Middle East">
              <option value="AED">AED &mdash; UAE Dirham</option>
              <option value="SAR">SAR &mdash; Saudi Riyal</option>
              <option value="TRY">TRY &mdash; Turkish Lira</option>
            </optgroup>
            <optgroup label="Europe">
              <option value="UAH">UAH &mdash; Ukrainian Hryvnia</option>
              <option value="PLN">PLN &mdash; Polish Zloty</option>
              <option value="RON">RON &mdash; Romanian Leu</option>
              <option value="CZK">CZK &mdash; Czech Koruna</option>
              <option value="HUF">HUF &mdash; Hungarian Forint</option>
            </optgroup>
          </select>
        </div>
        <span class="arrow">&rarr;</span>
        <div class="form-group">
          <label>To</label>
          <select id="sgTo">
            <option value="">(any)</option>
            <optgroup label="Latin America">
              <option value="MXN">MXN &mdash; Mexico</option>
              <option value="BRL">BRL &mdash; Brazil</option>
              <option value="COP">COP &mdash; Colombia</option>
              <option value="ARS">ARS &mdash; Argentina</option>
              <option value="PEN">PEN &mdash; Peru</option>
              <option value="CLP">CLP &mdash; Chile</option>
              <option value="PYG">PYG &mdash; Paraguay 🇵🇾</option>
              <option value="UYU">UYU &mdash; Uruguay 🇺🇾</option>
              <option value="VES">VES &mdash; Venezuela</option>
            </optgroup>
            <optgroup label="Asia">
              <option value="PHP">PHP &mdash; Philippines</option>
              <option value="INR">INR &mdash; India</option>
              <option value="IDR">IDR &mdash; Indonesia</option>
              <option value="VND">VND &mdash; Vietnam</option>
              <option value="THB">THB &mdash; Thailand</option>
              <option value="BDT">BDT &mdash; Bangladesh</option>
              <option value="PKR">PKR &mdash; Pakistan</option>
            </optgroup>
            <optgroup label="Africa">
              <option value="NGN">NGN &mdash; Nigeria</option>
              <option value="KES">KES &mdash; Kenya</option>
              <option value="GHS">GHS &mdash; Ghana</option>
              <option value="ZAR">ZAR &mdash; South Africa</option>
              <option value="TZS">TZS &mdash; Tanzania</option>
              <option value="UGX">UGX &mdash; Uganda</option>
            </optgroup>
            <optgroup label="Middle East">
              <option value="AED">AED &mdash; UAE</option>
              <option value="SAR">SAR &mdash; Saudi Arabia</option>
              <option value="TRY">TRY &mdash; Turkey</option>
            </optgroup>
            <optgroup label="Europe">
              <option value="UAH">UAH &mdash; Ukraine</option>
              <option value="PLN">PLN &mdash; Poland</option>
              <option value="RON">RON &mdash; Romania</option>
              <option value="CZK">CZK &mdash; Czech Republic</option>
              <option value="HUF">HUF &mdash; Hungary</option>
            </optgroup>
            <optgroup label="Major Fiat">
              <option value="USD">USD</option>
              <option value="EUR">EUR</option>
              <option value="GBP">GBP</option>
              <option value="CAD">CAD</option>
              <option value="AUD">AUD</option>
              <option value="JPY">JPY</option>
            </optgroup>
            <optgroup label="Crypto">
              <option value="USDC">USDC</option>
              <option value="USDT">USDT</option>
              <option value="BTC">BTC</option>
              <option value="ETH">ETH</option>
            </optgroup>
          </select>
        </div>
        <div class="form-group" style="min-width:160px">
          <label>Provider name (optional)</label>
          <input type="text" id="sgProvider" maxlength="100" placeholder="e.g. M-Pesa, GCash, Nequi...">
        </div>
        <button class="submit-btn" id="sgSubmitBtn" onclick="submitSuggestion()">Submit</button>
      </div>
      <div id="matchHint" class="match-hint"></div>
      <div id="sgMsg" class="status-msg"></div>
    </div>

    <!-- Existing suggestions -->
    <h2>Existing suggestions</h2>
    <div id="suggestionsList">
      <div class="empty-state">Loading suggestions...</div>
    </div>

    <!-- API note for bots -->
    <div class="api-note">
      <strong>Bots:</strong> use <code>POST /v1/suggestions</code> with <code>{"name": "...", "fingerprint": "..."}</code>.
      Upvote with <code>POST /v1/suggestions/{id}/upvote</code> with <code>{"fingerprint": "..."}</code>.
    </div>

    <p class="meta-text">
      Coinnect is mission-driven and open source &middot; <a href="/">Live rates</a> &middot; <a href="/whitepaper">Whitepaper</a>
    </p>
  </div>

  <script>
    // ---- Fingerprint ----
    function getFingerprint(){
      let fp=localStorage.getItem('_fp');
      if(fp)return fp;
      const arr=new Uint8Array(16);
      crypto.getRandomValues(arr);
      fp=Array.from(arr).map(b=>b.toString(16).padStart(2,'0')).join('');
      localStorage.setItem('_fp',fp);
      return fp;
    }

    // ---- Escape HTML ----
    function esc(s){if(s==null)return'';const d=document.createElement('div');d.textContent=String(s);return d.innerHTML;}

    // ---- Status badges ----
    const BADGE_MAP={
      'open':['Open','badge-open'],
      'considering':['Considering','badge-considering'],
      'integrated':['Integrated','badge-integrated'],
      'needs-api':['Needs API','badge-needs-api'],
      'accepted':['Accepted','badge-accepted'],
      'rejected':['Rejected','badge-rejected'],
    };
    function badge(status){
      const [label,cls]=BADGE_MAP[status]||BADGE_MAP['open'];
      return `<span class="badge ${cls}">${label}</span>`;
    }

    // ---- State ----
    let allSuggestions=[];

    // ---- Load suggestions ----
    async function loadSuggestions(){
      try{
        const r=await fetch('/v1/suggestions?status=all');
        const d=await r.json();
        allSuggestions=d.suggestions||[];
        renderSuggestions(allSuggestions);
      }catch(e){
        document.getElementById('suggestionsList').innerHTML='<div class="empty-state">Could not load suggestions.</div>';
      }
    }

    function renderSuggestions(list){
      const el=document.getElementById('suggestionsList');
      if(!list.length){el.innerHTML='<div class="empty-state">No suggestions yet &mdash; be the first!</div>';return;}
      el.innerHTML=list.map(s=>`
        <div class="sg-item">
          <button onclick="voteSuggestion(${s.id},this)" class="vote-btn" title="Upvote this suggestion">
            <span class="arrow-up">&#9650;</span>
            <span class="count">${s.votes}</span>
          </button>
          <div style="flex:1;min-width:0">
            <div>
              <span class="sg-name">${esc(s.name)}</span>
              ${badge(s.status)}
            </div>
            ${s.note?`<div class="note-text">${esc(s.note)}</div>`:''}
            ${s.admin_note?`<div class="admin-note"><span style="flex-shrink:0">&#8505;&#65039;</span><span>${esc(s.admin_note)}</span></div>`:''}
          </div>
        </div>
      `).join('');
    }

    // ---- Auto-check for duplicates ----
    function buildName(){
      const from=document.getElementById('sgFrom').value;
      const to=document.getElementById('sgTo').value;
      const prov=document.getElementById('sgProvider').value.trim();
      let parts=[];
      if(from&&to) parts.push(from+' to '+to);
      else if(from) parts.push(from);
      else if(to) parts.push(to);
      if(prov) parts.push(prov);
      return parts.join(' — ');
    }

    function checkDuplicates(){
      const hint=document.getElementById('matchHint');
      const from=document.getElementById('sgFrom').value.toUpperCase();
      const to=document.getElementById('sgTo').value.toUpperCase();
      const prov=document.getElementById('sgProvider').value.trim().toLowerCase();

      if(!from&&!to&&!prov){hint.style.display='none';return;}

      const matches=allSuggestions.filter(s=>{
        const n=s.name.toLowerCase();
        if(prov&&n.includes(prov))return true;
        if(from&&to&&n.includes(from.toLowerCase())&&n.includes(to.toLowerCase()))return true;
        return false;
      });

      if(matches.length){
        hint.style.display='block';
        hint.innerHTML='Already suggested: '+matches.map(m=>
          `<strong>${esc(m.name)}</strong> (${m.votes} vote${m.votes!==1?'s':''}) &mdash; vote instead?`
        ).join(', ');
      }else{
        hint.style.display='none';
      }
    }

    document.getElementById('sgFrom').addEventListener('change',checkDuplicates);
    document.getElementById('sgTo').addEventListener('change',checkDuplicates);
    document.getElementById('sgProvider').addEventListener('input',checkDuplicates);

    // ---- Submit ----
    async function submitSuggestion(){
      const name=buildName();
      const msg=document.getElementById('sgMsg');
      if(!name){msg.textContent='Please select currencies or enter a provider name.';return;}

      const btn=document.getElementById('sgSubmitBtn');
      btn.disabled=true;
      btn.textContent='Submitting...';
      const fp=getFingerprint();
      try{
        const r=await fetch('/v1/suggestions',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify({name:name,fingerprint:fp})
        });
        if(r.ok){
          document.getElementById('sgFrom').value='';
          document.getElementById('sgTo').value='';
          document.getElementById('sgProvider').value='';
          document.getElementById('matchHint').style.display='none';
          msg.textContent='Submitted! Thanks for the suggestion.';
          setTimeout(()=>{msg.textContent='';},4000);
          loadSuggestions();
        }else{
          const d=await r.json();
          msg.textContent=d.detail||'Error submitting.';
        }
      }catch(e){
        msg.textContent='Network error. Try again.';
      }
      btn.disabled=false;
      btn.textContent='Submit';
    }

    // ---- Vote ----
    async function voteSuggestion(id,btn){
      const fp=getFingerprint();
      try{
        const r=await fetch('/v1/suggestions/'+id+'/upvote',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify({fingerprint:fp})
        });
        const d=await r.json();
        if(d.votes!==undefined){
          btn.querySelector('.count').textContent=d.votes;
          btn.classList.add('voted');
          btn.disabled=true;
        }else if(d.detail){
          btn.classList.add('voted');
          btn.disabled=true;
        }
      }catch(e){}
    }

    // ---- Init ----
    loadSuggestions();
  </script>
</body>
</html>""")


@app.get("/send/{from_country}/{to_country}", include_in_schema=False)
async def corridor_page_by_country(from_country: str, to_country: str):
    """Redirect country-based corridors to canonical currency-pair URL."""
    from fastapi.responses import RedirectResponse
    pair = resolve_country_corridor(from_country, to_country)
    if not pair:
        return HTMLResponse(
            "<html><head><meta name='robots' content='noindex'></head><body>"
            "<h2>Country not found</h2>"
            "<p><a href='/explore'>See all corridors</a></p></body></html>",
            status_code=404,
        )
    from_c, to_c = pair
    return RedirectResponse(
        url=f"/send/{from_c.lower()}-to-{to_c.lower()}",
        status_code=301,
    )


@app.get("/send/{from_country}/{to_country}/{from_currency}/{to_currency}/{amount}", include_in_schema=False)
async def corridor_page_by_amount(from_country: str, to_country: str, from_currency: str, to_currency: str, amount: str):
    """The corridor page for one amount: /send/mx/us/mxn/usd/1000"""
    codes = (from_country.lower(), to_country.lower())
    from_c, to_c, value = from_currency.upper(), to_currency.upper(), parse_amount(amount)
    if (not all(c in COUNTRY_CODES for c in codes) or from_c not in CURRENCY_NAMES or to_c not in CURRENCY_NAMES
            or from_c == to_c or value is None):
        return HTMLResponse(
            "<html><head><meta name='robots' content='noindex, nofollow'></head><body>"
            "<h2>Page not found</h2>"
            "<p>The address is /send/from country/to country/from currency/to currency/amount, "
            "for example <a href='/send/mx/us/mxn/usd/1000'>/send/mx/us/mxn/usd/1000</a>.</p>"
            "<p><a href='/explore'>See all corridors</a></p></body></html>",
            status_code=404,
        )
    cache_key = f"corridor:{codes[0]}:{codes[1]}:{from_c}:{to_c}:{format_amount(value)}"
    page_html = _cache_get(cache_key)
    if not page_html:
        edges = get_cached_edges()
        if not edges:
            return HTMLResponse(
                '<html><head><meta http-equiv="refresh" content="30"></head><body><h2>Loading exchange data...</h2>'
                "<p>Rates are being refreshed. Please try again in 30 seconds.</p></body></html>",
                status_code=503,
                headers={"Retry-After": "30"},
            )
        page_html = render_corridor_page(from_c, to_c, edges, amount=value, countries=codes)
        _cache_set(cache_key, page_html)
    return HTMLResponse(page_html, headers={
        "Cache-Control": f"public, max-age={REFRESH_INTERVAL_S}, stale-while-revalidate=600"})


@app.get("/report", include_in_schema=False)
async def report_page():
    return HTMLResponse(render_report_page())


@app.get("/alerts", include_in_schema=False)
async def alerts_page():
    from coinnect import alerts
    if not alerts.enabled():
        raise HTTPException(404, "Rate alerts are not available.")
    return HTMLResponse(render_alerts_page())


def _country_code_redirect(slug: str):
    async def go():
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url=f"/rates/{slug}", status_code=301)
    return go


# /mx, /ar, /br: the short address of each country page. One route per known code, so other paths keep their 404.
for _code, _slug in COUNTRY_CODES.items():
    app.add_api_route(f"/{_code}", _country_code_redirect(_slug), methods=["GET"], include_in_schema=False)


@app.get("/send/{corridor}", include_in_schema=False)
async def corridor_page(corridor: str):
    """SEO corridor page: /send/usd-to-mxn"""
    corridor = corridor.lower().strip()
    parts = corridor.split("-to-")
    if len(parts) != 2:
        return HTMLResponse("<html><body><h2>Invalid corridor</h2><p><a href='/'>Back</a></p></body></html>", status_code=404)

    from_c, to_c = parts[0].upper(), parts[1].upper()

    # Validate currencies — return 404 + noindex for unknown pairs.
    # Pentest 2026-04-06: html.escape user-controlled path components to
    # prevent reflected XSS via crafted /send/<...>-to-<...> URLs.
    if from_c not in CURRENCY_NAMES or to_c not in CURRENCY_NAMES:
        safe_from = html.escape(from_c)
        safe_to = html.escape(to_c)
        return HTMLResponse(
            "<html><head><meta name='robots' content='noindex, nofollow'></head>"
            "<body><h2>Unknown currency pair</h2>"
            f"<p>We don't have data for {safe_from} to {safe_to}.</p>"
            "<p><a href='/'>Find your corridor</a></p></body></html>",
            status_code=404,
        )

    cache_key = f"corridor:{from_c}:{to_c}"
    cached = _cache_get(cache_key)
    if cached:
        resp = HTMLResponse(cached)
        resp.headers["Cache-Control"] = f"public, max-age={REFRESH_INTERVAL_S}, stale-while-revalidate=600"
        return resp

    edges = get_cached_edges()
    if not edges:
        return HTMLResponse(
            "<html><body><h2>Loading exchange data...</h2>"
            "<p>Rates are being refreshed. Please try again in 30 seconds.</p>"
            "<p><a href='/'>Back to Coinnect</a></p>"
            '<meta http-equiv="refresh" content="30"></body></html>',
            status_code=503,
            headers={"Retry-After": "30"},
        )

    page_html = render_corridor_page(from_c, to_c, edges)
    _cache_set(cache_key, page_html)
    resp = HTMLResponse(page_html)
    resp.headers["Cache-Control"] = f"public, max-age={REFRESH_INTERVAL_S}, stale-while-revalidate=600"
    return resp


async def _niche_response(slug: str):
    cache_key = f"niche:{slug}"
    cached = _cache_get(cache_key)
    if cached:
        resp = HTMLResponse(cached)
        resp.headers["Cache-Control"] = f"public, max-age={REFRESH_INTERVAL_S}, stale-while-revalidate=600"
        return resp
    edges = get_cached_edges()
    if not edges:
        return HTMLResponse(
            "<html><body><h2>Loading exchange data...</h2>"
            "<p>Rates are being refreshed. Please try again in 30 seconds.</p>"
            "<p><a href='/'>Back to Coinnect</a></p>"
            '<meta http-equiv="refresh" content="30"></body></html>',
            status_code=503,
            headers={"Retry-After": "30"},
        )
    page_html = render_niche_page(slug, edges)
    _cache_set(cache_key, page_html)
    resp = HTMLResponse(page_html)
    resp.headers["Cache-Control"] = f"public, max-age={REFRESH_INTERVAL_S}, stale-while-revalidate=600"
    return resp


@app.get("/usd-to-ars-blue-rate-api", include_in_schema=False)
async def niche_usd_ars_blue_api():
    return await _niche_response("usd-to-ars-blue-rate-api")


@app.get("/open-source-money-transfer-comparison", include_in_schema=False)
async def niche_open_source_comparison():
    return await _niche_response("open-source-money-transfer-comparison")


@app.get("/rates/{slug}", include_in_schema=False)
async def rates_page(slug: str):
    """Country page (/rates/mexico) or snapshot page (/rates/123)."""
    # If slug is numeric, serve the snapshot page
    if slug.isdigit():
        return await snapshot_page_inner(int(slug))
    # Otherwise treat as country slug
    cache_key = f"country:{slug}"
    cached = _cache_get(cache_key)
    if cached:
        return HTMLResponse(cached)

    if slug not in COUNTRY_DATA:
        return HTMLResponse(
            "<html><body><h2>Country not found</h2>"
            "<p><a href='/'>Back to Coinnect</a></p></body></html>",
            status_code=404,
        )

    edges = get_cached_edges()
    if not edges:
        return HTMLResponse(
            "<html><body><h2>Loading exchange data...</h2>"
            "<p>Rates are being refreshed. Please try again in 30 seconds.</p>"
            "<p><a href='/'>Back to Coinnect</a></p>"
            '<meta http-equiv="refresh" content="30"></body></html>',
            status_code=503,
            headers={"Retry-After": "30"},
        )

    page_html = render_country_page(slug, edges)
    if not page_html:
        return HTMLResponse("<html><body><h2>Country not found</h2><p><a href='/'>Back</a></p></body></html>", status_code=404)

    _cache_set(cache_key, page_html)
    return HTMLResponse(page_html)


async def snapshot_page_inner(snapshot_id: int):
    """Human-readable permalink for a rate snapshot."""
    from coinnect.db.history import get_snapshot_by_id
    snap = get_snapshot_by_id(snapshot_id)
    if not snap:
        return HTMLResponse("<html><body><h2>Snapshot not found</h2><p><a href='/'>← Back</a></p></body></html>", status_code=404)

    ts = html.escape(str(snap.get("captured_at", "")))
    from_c = html.escape(str(snap.get("from_currency", "")))
    to_c = html.escape(str(snap.get("to_currency", "")))
    amount = snap.get("amount", 0)
    routes = snap.get("routes", [])
    if not routes and not snap.get("note"):
        return HTMLResponse("<html><body><h2>Nothing saved</h2><p>This snapshot has no routes.</p>"
                            "<p><a href='/'>Back to Coinnect</a></p></body></html>")
    if not routes:  # every price saved here came from a company we no longer show
        return HTMLResponse("<html><body><h2>No live prices</h2><p>Every price saved in this snapshot came from a company whose terms "
                            "do not let us publish it without permission, so there is nothing left to show.</p><p><a href='/sources#removed'>See which</a> · "
                            "<a href='/'>Back to Coinnect</a></p></body></html>")

    def color_for_rank(i: int) -> str:
        if i == 0: return "#059669"   # emerald
        if i == 1: return "#2563eb"   # blue
        return "#6b7280"

    rows_html = ""
    for i, r in enumerate(routes):
        via = html.escape(str(r.get("via", "—")))
        cost = r.get("total_cost_pct", 0)
        recv = r.get("they_receive", 0)
        label = html.escape(str(r.get("label", f"Option {i+1}")))
        mins = r.get("total_time_minutes", 0)
        h = mins // 60
        m = mins % 60
        time_str = f"{h}h {m}m" if h else f"{m}m"
        badge_color = color_for_rank(i)
        rows_html += f"""
        <tr>
          <td><span style="display:inline-block;padding:.2rem .6rem;border-radius:12px;background:{badge_color};color:#fff;font-size:.78rem;font-weight:600">{label}</span></td>
          <td style="font-family:monospace">{via}</td>
          <td style="text-align:right;font-weight:600;color:{badge_color}">{cost:.2f}%</td>
          <td style="text-align:right">{recv:,.2f} {to_c}</td>
          <td style="text-align:right;color:#6b7280">{time_str}</td>
        </tr>"""

    api_url = f"https://coinnect.bot/v1/snapshot/{snapshot_id}"
    ts_display = ts[:19].replace("T", " ") + " UTC" if ts else "unknown"

    return HTMLResponse(f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Rate snapshot #{snapshot_id} — {from_c}→{to_c} {amount:g} | Coinnect</title>
  <meta name="description" content="Archived rate comparison: {amount:g} {from_c} to {to_c} captured {ts_display}. Open data by Coinnect.">
  <meta property="og:title" content="Coinnect: {amount:g} {from_c}→{to_c} snapshot #{snapshot_id}">
  <meta property="og:description" content="{'First route shown' if snap.get('note') else 'Best route'}: {routes[0].get('total_cost_pct',0):.2f}% via {routes[0].get('via','?')} — captured {ts_display}">
  <style>
    *{{box-sizing:border-box;margin:0;padding:0}}
    body{{font-family:system-ui,sans-serif;background:#f8fafc;color:#1a1a1a;line-height:1.6}}
    .topnav{{position:sticky;top:0;background:rgba(255,255,255,.95);backdrop-filter:blur(8px);
             border-bottom:1px solid #e2e8f0;display:flex;align-items:center;
             justify-content:space-between;padding:.75rem 1.5rem}}
    .logo{{display:flex;align-items:center;gap:.5rem;text-decoration:none;color:#1a1a1a;font-weight:700}}
    .back{{text-decoration:none;color:#6b7280;font-size:.85rem;padding:.35rem .8rem;
           border:1px solid #e2e8f0;border-radius:8px;background:#fff}}
    .back:hover{{color:#06b6d4;border-color:#06b6d4}}
    .card{{max-width:700px;margin:2rem auto;background:#fff;border-radius:16px;
           box-shadow:0 1px 4px rgba(0,0,0,.06);overflow:hidden}}
    .card-header{{padding:1.5rem 1.5rem 1rem;border-bottom:1px solid #f1f5f9}}
    .badge-snap{{display:inline-block;padding:.2rem .7rem;border-radius:999px;
                background:#f0fdfe;color:#0891b2;font-size:.75rem;font-weight:600;
                border:1px solid #bae6fd;margin-bottom:.8rem}}
    h1{{font-size:1.6rem;font-weight:700;margin-bottom:.3rem}}
    .meta{{color:#6b7280;font-size:.85rem}}
    .meta a{{color:#06b6d4;text-decoration:none}}
    .meta a:hover{{text-decoration:underline}}
    table{{width:100%;border-collapse:collapse;font-size:.88rem}}
    th{{background:#f8fafc;padding:.7rem 1rem;text-align:left;color:#6b7280;font-weight:600;
        font-size:.78rem;text-transform:uppercase;letter-spacing:.04em;border-bottom:2px solid #e2e8f0}}
    th:not(:first-child){{text-align:right}}
    td{{padding:.75rem 1rem;border-bottom:1px solid #f1f5f9;vertical-align:middle}}
    tr:last-child td{{border-bottom:none}}
    .footer{{padding:1rem 1.5rem;background:#f8fafc;font-size:.8rem;color:#9ca3af;display:flex;
             justify-content:space-between;align-items:center;flex-wrap:wrap;gap:.5rem}}
    .copy-btn{{cursor:pointer;background:none;border:1px solid #e2e8f0;border-radius:6px;
              padding:.25rem .6rem;font-size:.75rem;color:#6b7280}}
    .copy-btn:hover{{border-color:#06b6d4;color:#06b6d4}}
    @media(max-width:500px){{h1{{font-size:1.25rem}}th,td{{padding:.5rem .75rem}}}}
  </style>
</head>
<body>
  <nav class="topnav">
    <a href="/" class="logo">
      <svg width="24" height="24" viewBox="0 0 44 44" xmlns="http://www.w3.org/2000/svg"><circle cx="16" cy="22" r="11" fill="none" stroke="#06b6d4" stroke-width="2.5"/><circle cx="28" cy="22" r="11" fill="none" stroke="#06b6d4" stroke-width="2.5"/><path d="M8 22 L36 22" stroke="#06b6d4" stroke-width="2" stroke-linecap="round"/><path d="M32 18 L36 22 L32 26" fill="none" stroke="#06b6d4" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><circle cx="8" cy="22" r="2" fill="#06b6d4"/></svg>
      Coinnect
    </a>
    <a href="/" class="back">← Live rates</a>
  </nav>

  <div class="card">
    <div class="card-header">
      <div class="badge-snap">📸 Archived snapshot #{snapshot_id}</div>
      <h1>{amount:g} {from_c} → {to_c}</h1>
      <p class="meta">Captured <strong>{ts_display}</strong> &nbsp;·&nbsp;
        <a href="{api_url}" target="_blank">JSON data ↗</a> &nbsp;·&nbsp;
        <button class="copy-btn" onclick="navigator.clipboard.writeText(location.href).then(()=>this.textContent='Copied!')">Copy link</button>
      </p>
    </div>
    <table>
      <thead>
        <tr>
          <th>Route</th><th>Provider path</th><th>Fee %</th><th>Recipient gets</th><th>Time</th>
        </tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>
    <div class="footer">
      <span>Open data · CC-BY 4.0 · <a href="https://coinnect.bot" style="color:#06b6d4">coinnect.bot</a></span>
      <span>Rates are historical — verify live at coinnect.bot before sending</span>
    </div>
  </div>
</body>
</html>""")


@app.get("/exchanges", include_in_schema=False)
async def exchanges_directory_page():
    """List all exchange profiles."""
    cache_key = "exchanges_directory"
    cached = _cache_get(cache_key)
    if cached:
        return HTMLResponse(cached)
    page_html = generate_exchanges_directory()
    _cache_set(cache_key, page_html)
    return HTMLResponse(page_html)


@app.get("/exchange/{slug}", include_in_schema=False)
async def exchange_profile(slug: str):
    """Serve an exchange profile page — Wikipedia-style factual reference."""
    cache_key = f"exchange:{slug}"
    cached = _cache_get(cache_key)
    if cached:
        return HTMLResponse(cached)
    page_html = generate_exchange_page(slug)
    if not page_html:
        raise HTTPException(404, detail="Exchange not found")
    _cache_set(cache_key, page_html)
    return HTMLResponse(page_html)


WHITEPAPER_JSONLD = json.dumps({
    "@context": "https://schema.org",
    "@type": "TechArticle",
    "headline": "Coinnect Whitepaper — The Open Routing Layer for Global Money",
    "description": "Coinnect white paper: open-source money routing layer. Finds cheapest path between any currencies via fiat, crypto, and P2P networks.",
    "url": "https://coinnect.bot/whitepaper",
    "mainEntityOfPage": "https://coinnect.bot/whitepaper",
    "image": "https://coinnect.bot/static/og-image.png",
    "inLanguage": "en",
    "author": {"@type": "Organization", "name": "Coinnect", "url": "https://coinnect.bot"},
    "publisher": {"@type": "Organization", "name": "Coinnect", "url": "https://coinnect.bot"},
}, ensure_ascii=False).replace("</", "<\\/")


@app.get("/docs", include_in_schema=False)
async def swagger_docs():
    """Swagger UI with a canonical link and meta description (was FastAPI's bare default)."""
    from fastapi.openapi.docs import get_swagger_ui_html
    resp = get_swagger_ui_html(openapi_url="/openapi.json", title="Coinnect API docs")
    head = (
        '<link rel="canonical" href="https://coinnect.bot/docs">'
        '<meta name="description" content="Coinnect REST API reference (OpenAPI 3.1): quote, routes, '
        'rates and API keys for the free open map of global money. Free for humans and AI agents.">'
        '<meta property="og:title" content="Coinnect API docs">'
        '<meta property="og:type" content="website">'
        '<meta property="og:url" content="https://coinnect.bot/docs">'
        '<meta property="og:image" content="https://coinnect.bot/static/og-image.png">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        # Swagger's version and spec-url chips are white on light grey and fail contrast.
        '<style>.swagger-ui .info .title small pre.version,.swagger-ui .info .title small.version-stamp pre.version{color:#fff}'
        '.swagger-ui .info .title small{background:#4b5563!important}.swagger-ui .info .title small.version-stamp{background:#3f6212!important}'
        '.swagger-ui .info a{color:#1d4ed8!important;text-decoration:underline}'
        # Method badges: white on Swagger's pastel blue and green is about 2:1.
        '.swagger-ui .opblock-get .opblock-summary-method{background:#0b5cad!important}'
        '.swagger-ui .opblock-post .opblock-summary-method{background:#0f6b45!important}'
        '.swagger-ui .opblock-put .opblock-summary-method{background:#8a5300!important}'
        '.swagger-ui .opblock-delete .opblock-summary-method{background:#b3261e!important}'
        '.swagger-ui .opblock-patch .opblock-summary-method{background:#0f6b63!important}'
        '.swagger-ui .json-schema-2020-12-expand-deep-button{color:#4b5563!important}</style>'
    )
    html_body = resp.body.decode().replace("<html>", '<html lang="en">', 1).replace("<head>", "<head>" + head, 1)
    return HTMLResponse(html_body)


WHITEPAPER_CTA = (
    '<div class="cn-cta">'
    '<a class="primary" href="/" data-i18n="cta_quote">Try a live quote</a>'
    '<a href="/#api" data-i18n="key_title">Get your API key</a>'
    '</div>'
)


@app.get("/whitepaper", include_in_schema=False)
async def whitepaper():
    import markdown as md_lib
    text = (DOCS_DIR / "whitepaper.md").read_text()
    body = md_lib.markdown(text, extensions=["tables", "fenced_code", "nl2br", "toc"])
    # Cache-bust SVG images
    import time as _t
    _cb = str(int(_t.time()))
    body = body.replace('/static/routing-diagram.svg', f'/static/routing-diagram.svg?v={_cb}')
    body = body.replace('/static/architecture.svg', f'/static/architecture.svg?v={_cb}')
    body = body.replace("</h1>", "</h1>" + WHITEPAPER_CTA, 1)
    resp = HTMLResponse(f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Coinnect Whitepaper — The Open Routing Layer for Global Money</title>
  <meta name="description" content="Coinnect white paper: open-source money routing layer. Finds cheapest path between any currencies via fiat, crypto, and P2P networks. Mission-driven, no affiliate fees.">
  <link rel="canonical" href="https://coinnect.bot/whitepaper">
  <link rel="icon" type="image/svg+xml" href="/static/logo.svg">
  <meta property="og:type" content="article">
  <meta property="og:url" content="https://coinnect.bot/whitepaper">
  <meta property="og:title" content="Coinnect Whitepaper — The Open Routing Layer for Global Money">
  <meta property="og:description" content="Coinnect white paper: open-source money routing layer. Finds cheapest path between any currencies via fiat, crypto, and P2P networks. Mission-driven, no affiliate fees.">
  <meta property="og:image" content="https://coinnect.bot/static/og-image.png">
  <meta name="twitter:card" content="summary_large_image">
  <script type="application/ld+json">{WHITEPAPER_JSONLD}</script>
  <link rel="stylesheet" href="/static/fonts/fonts.css">
  <link rel="stylesheet" href="/static/site.css?v=20261228f">
  <script>try{{var th=localStorage.getItem("koa-theme");if(th!=="light"&&th!=="dark")th=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.setAttribute("data-theme",th);}}catch(e){{}}</script>
  <style>
    /* Colours, type and shapes come from static/site.css; the header from static/page-chrome.js */
    body{{padding-bottom:0;line-height:1.7;}}
    :root{{--cn-bg:var(--water);--cn-fg:var(--text);--cn-muted:var(--dim);--cn-line:transparent;--cn-accent:var(--brand);--cn-on-accent:var(--brand-ink);--cn-note-bg:var(--panel);}}
    .content{{max-width:760px;margin:0 auto;padding:2.5rem 1.25rem 4rem;overflow-wrap:break-word;}}
    .content h1{{font-size:2.25rem;line-height:1.15;margin:0 0 1rem;max-width:none;text-wrap:balance;}}
    .content h2{{font-size:1.45rem;line-height:1.25;margin:3rem 0 .8rem;}}
    .content h3{{font-size:1.1rem;margin:2rem 0 .5rem;}}
    h2[id],h3[id]{{scroll-margin-top:90px;}}
    .content p,.content li{{color:var(--dim);}} .content p{{margin:.9rem 0;}} .content li{{margin:.4rem 0;}} .content strong{{color:var(--text);}}
    .content p a,.content li a,.content td a{{color:var(--brand);text-decoration:underline;text-underline-offset:3px;}}
    .content code{{font-family:var(--code);background:var(--panel);padding:.15em .45em;border-radius:8px;font-size:.88em;overflow-wrap:anywhere;}}
    .content pre{{background:var(--panel);padding:1.1rem 1.25rem;border-radius:var(--r);overflow-x:auto;}}
    .content pre code{{background:none;padding:0;overflow-wrap:normal;}}
    .content hr{{border:0;border-top:1px solid var(--line);margin:2.5rem 0;}}
    .content blockquote{{margin:1.5rem 0;padding:1rem 1.4rem;border-radius:var(--r);background:var(--panel);}}
    .content table{{display:block;overflow-x:auto;border-collapse:collapse;max-width:100%;margin:1.5rem 0;font-size:.9rem;}}
    .content th{{background:var(--panel-2);text-align:left;padding:.6rem .8rem;}}
    .content td{{padding:.6rem .8rem;border-bottom:1px solid var(--line);}}
    .content img{{display:block;max-width:100%;height:auto;background:#fff;border-radius:var(--r);}}
    .progress{{position:fixed;top:0;left:0;height:3px;background:var(--brand);width:0%;z-index:200;}}
    @media(max-width:600px){{.content h1{{font-size:1.75rem;}}}}
  </style>
  {UMAMI_TAG}
</head>
<body>
  <div class="progress" id="prog"></div>

  <header class="cn-bar">
    <a class="cn-logo" href="/" aria-label="Coinnect home">
      <svg width="28" height="28" viewBox="0 0 44 44" xmlns="http://www.w3.org/2000/svg"><circle cx="16" cy="22" r="11" fill="none" stroke="var(--brand)" stroke-width="2.5"/><circle cx="28" cy="22" r="11" fill="none" stroke="var(--brand)" stroke-width="2.5"/><path d="M8 22 L36 22" stroke="var(--brand)" stroke-width="2" stroke-linecap="round"/><path d="M32 18 L36 22 L32 26" fill="none" stroke="var(--brand)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><circle cx="8" cy="22" r="2" fill="var(--brand)"/></svg>
      Coinnect
    </a>
    <nav class="cn-nav" aria-label="Site">
      <a href="/" data-i18n="back_app">&larr; Back to app</a>
      <a href="/about" data-i18n="nav_about">About</a>
      <a href="/whitepaper" aria-current="page" data-i18n="nav_whitepaper">Whitepaper</a>
      <a href="/docs" data-i18n="nav_api">API docs</a>
      <a href="/#api" data-i18n="nav_pricing">Pricing</a>
      <div id="langPicker"></div>
    </nav>
  </header>
  <p id="enNote" class="cn-en-note" data-i18n="page_en_only">This page is in English. The menu and buttons follow the language you pick.</p>

  <main class="content" role="main" dir="ltr" lang="en">
    {body}
  </main>

  <script src="/static/i18n.js?v=2026.11.23.1"></script>
  <script src="/static/page-chrome.js?v=2026.11.23.1"></script>
  <script>
    const prog=document.getElementById('prog');
    window.addEventListener('scroll',()=>{{
      const h=document.documentElement;
      const pct=(h.scrollTop/(h.scrollHeight-h.clientHeight))*100;
      prog.style.width=Math.min(pct,100)+'%';
    }},{{passive:true}});
  </script>
</body>
</html>""")
    resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp


def run() -> None:
    """Console script `coinnect-api`: one worker, because each process runs its own refresher."""
    import os

    import uvicorn

    uvicorn.run(app, host=os.environ.get("COINNECT_HOST", "127.0.0.1"), port=int(os.environ.get("COINNECT_PORT", "8100")))


if __name__ == "__main__":
    run()
