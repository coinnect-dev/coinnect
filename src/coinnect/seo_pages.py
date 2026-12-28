"""
SEO pages — server-rendered corridor and country pages for search engine indexing.

Generates lightweight HTML with inline CSS, JSON-LD structured data, OG tags,
canonical URLs, and hreflang tags. No JavaScript required to render content.
"""

from coinnect import removed
from coinnect import REFRESH_INTERVAL_S, alerts
import html
import json
import re
import time
import logging
from datetime import datetime, UTC
from pathlib import Path
from typing import Any
from urllib.parse import quote

from coinnect import freshness
from coinnect.annotate import route_class
from coinnect.routing.engine import FIAT_HUBS, Edge, build_public_quote, QuoteResult
from coinnect.routing.roles import is_executable
from coinnect.routing.venue_terms import route_terms

logger = logging.getLogger(__name__)

BASE_URL = "https://coinnect.bot"

# ── Corridor definitions ─────────────────────────────────────────────────────

TOP_CORRIDORS: list[tuple[str, str]] = [
    ("USD", "MXN"), ("USD", "INR"), ("USD", "PHP"), ("USD", "NGN"), ("USD", "BRL"),
    ("USD", "COP"), ("USD", "PKR"), ("USD", "BDT"), ("USD", "KES"), ("USD", "GHS"),
    ("EUR", "MXN"), ("EUR", "NGN"), ("EUR", "PHP"), ("EUR", "INR"), ("EUR", "TRY"),
    ("GBP", "INR"), ("GBP", "PHP"), ("GBP", "NGN"), ("GBP", "PKR"),
    ("AED", "INR"), ("AED", "PHP"), ("AED", "PKR"),
    ("CAD", "PHP"), ("CAD", "INR"),
    ("USD", "PYG"), ("USD", "UYU"), ("PYG", "USD"), ("UYU", "USD"),
    ("MXN", "USD"), ("BRL", "USD"), ("PHP", "USD"), ("INR", "USD"),
    ("NGN", "USD"), ("KES", "USD"),
]

# Default amounts for corridor pages (realistic transfer sizes)
DEFAULT_AMOUNTS: dict[str, float] = {
    "USD": 500, "EUR": 500, "GBP": 400, "CAD": 600, "AED": 2000,
    "MXN": 10000, "BRL": 2500, "PHP": 25000, "INR": 40000,
    "NGN": 500000, "KES": 50000, "PYG": 5000000, "UYU": 5000,
}

# ── Country definitions ───────────────────────────────────────────────────────

COUNTRY_DATA: dict[str, dict[str, Any]] = {
    "mexico": {
        "name": "Mexico", "currency": "MXN", "flag": "MX",
        "inbound": [("USD", "MXN"), ("EUR", "MXN"), ("GBP", "MXN"), ("CAD", "MXN")],
        "outbound": [("MXN", "USD"), ("MXN", "EUR")],
    },
    "india": {
        "name": "India", "currency": "INR", "flag": "IN",
        "inbound": [("USD", "INR"), ("EUR", "INR"), ("GBP", "INR"), ("AED", "INR"), ("CAD", "INR")],
        "outbound": [("INR", "USD")],
    },
    "philippines": {
        "name": "Philippines", "currency": "PHP", "flag": "PH",
        "inbound": [("USD", "PHP"), ("EUR", "PHP"), ("GBP", "PHP"), ("AED", "PHP"), ("CAD", "PHP")],
        "outbound": [("PHP", "USD")],
    },
    "nigeria": {
        "name": "Nigeria", "currency": "NGN", "flag": "NG",
        "inbound": [("USD", "NGN"), ("EUR", "NGN"), ("GBP", "NGN")],
        "outbound": [("NGN", "USD")],
    },
    "brazil": {
        "name": "Brazil", "currency": "BRL", "flag": "BR",
        "inbound": [("USD", "BRL"), ("EUR", "BRL")],
        "outbound": [("BRL", "USD")],
    },
    "colombia": {
        "name": "Colombia", "currency": "COP", "flag": "CO",
        "inbound": [("USD", "COP"), ("EUR", "COP")],
        "outbound": [("COP", "USD")],
    },
    "pakistan": {
        "name": "Pakistan", "currency": "PKR", "flag": "PK",
        "inbound": [("USD", "PKR"), ("GBP", "PKR"), ("AED", "PKR")],
        "outbound": [("PKR", "USD")],
    },
    "bangladesh": {
        "name": "Bangladesh", "currency": "BDT", "flag": "BD",
        "inbound": [("USD", "BDT")],
        "outbound": [("BDT", "USD")],
    },
    "kenya": {
        "name": "Kenya", "currency": "KES", "flag": "KE",
        "inbound": [("USD", "KES"), ("EUR", "KES"), ("GBP", "KES")],
        "outbound": [("KES", "USD")],
    },
    "ghana": {
        "name": "Ghana", "currency": "GHS", "flag": "GH",
        "inbound": [("USD", "GHS"), ("EUR", "GHS"), ("GBP", "GHS")],
        "outbound": [("GHS", "USD")],
    },
    "turkey": {
        "name": "Turkey", "currency": "TRY", "flag": "TR",
        "inbound": [("USD", "TRY"), ("EUR", "TRY")],
        "outbound": [("TRY", "USD"), ("TRY", "EUR")],
    },
    "argentina": {
        "name": "Argentina", "currency": "ARS", "flag": "AR",
        "inbound": [("USD", "ARS"), ("EUR", "ARS")],
        "outbound": [("ARS", "USD")],
    },
    "uk": {
        "name": "United Kingdom", "currency": "GBP", "flag": "GB",
        "inbound": [("USD", "GBP"), ("EUR", "GBP")],
        "outbound": [("GBP", "INR"), ("GBP", "PHP"), ("GBP", "NGN"), ("GBP", "PKR")],
    },
    "usa": {
        "name": "United States", "currency": "USD", "flag": "US",
        "inbound": [("MXN", "USD"), ("BRL", "USD"), ("PHP", "USD"), ("INR", "USD"), ("NGN", "USD"), ("KES", "USD")],
        "outbound": [("USD", "MXN"), ("USD", "INR"), ("USD", "PHP"), ("USD", "NGN"), ("USD", "BRL"),
                     ("USD", "COP"), ("USD", "PKR"), ("USD", "BDT"), ("USD", "KES"), ("USD", "GHS")],
    },
    "canada": {
        "name": "Canada", "currency": "CAD", "flag": "CA",
        "inbound": [("USD", "CAD")],
        "outbound": [("CAD", "PHP"), ("CAD", "INR")],
    },
    "uae": {
        "name": "UAE", "currency": "AED", "flag": "AE",
        "inbound": [("USD", "AED")],
        "outbound": [("AED", "INR"), ("AED", "PHP"), ("AED", "PKR")],
    },
    "germany": {
        "name": "Germany", "currency": "EUR", "flag": "DE",
        "inbound": [("USD", "EUR")],
        "outbound": [("EUR", "MXN"), ("EUR", "NGN"), ("EUR", "PHP"), ("EUR", "INR"), ("EUR", "TRY")],
    },
    "france": {
        "name": "France", "currency": "EUR", "flag": "FR",
        "inbound": [("USD", "EUR")],
        "outbound": [("EUR", "MXN"), ("EUR", "NGN"), ("EUR", "PHP"), ("EUR", "INR"), ("EUR", "TRY")],
    },
    "japan": {
        "name": "Japan", "currency": "JPY", "flag": "JP",
        "inbound": [("USD", "JPY")],
        "outbound": [("JPY", "USD"), ("JPY", "PHP")],
    },
    "south-africa": {
        "name": "South Africa", "currency": "ZAR", "flag": "ZA",
        "inbound": [("USD", "ZAR"), ("GBP", "ZAR")],
        "outbound": [("ZAR", "USD")],
    },
    "hong-kong": {
        "name": "Hong Kong", "currency": "HKD", "flag": "HK",
        "inbound": [("USD", "HKD"), ("GBP", "HKD"), ("EUR", "HKD")],
        "outbound": [("HKD", "USD"), ("HKD", "EUR")],
    },
    "singapore": {
        "name": "Singapore", "currency": "SGD", "flag": "SG",
        "inbound": [("USD", "SGD"), ("GBP", "SGD"), ("AUD", "SGD")],
        "outbound": [("SGD", "USD"), ("SGD", "INR"), ("SGD", "PHP")],
    },
    "indonesia": {
        "name": "Indonesia", "currency": "IDR", "flag": "ID",
        "inbound": [("USD", "IDR"), ("SGD", "IDR")],
        "outbound": [("IDR", "USD")],
    },
    "thailand": {
        "name": "Thailand", "currency": "THB", "flag": "TH",
        "inbound": [("USD", "THB"), ("GBP", "THB")],
        "outbound": [("THB", "USD")],
    },
    "vietnam": {
        "name": "Vietnam", "currency": "VND", "flag": "VN",
        "inbound": [("USD", "VND"), ("EUR", "VND")],
        "outbound": [("VND", "USD")],
    },
    "australia": {
        "name": "Australia", "currency": "AUD", "flag": "AU",
        "inbound": [("USD", "AUD"), ("GBP", "AUD")],
        "outbound": [("AUD", "USD"), ("AUD", "INR"), ("AUD", "PHP")],
    },
    "paraguay": {
        "name": "Paraguay", "currency": "PYG", "flag": "PY",
        "inbound": [("USD", "PYG"), ("EUR", "PYG"), ("BRL", "PYG"), ("ARS", "PYG")],
        "outbound": [("PYG", "USD"), ("PYG", "EUR"), ("PYG", "BRL"), ("PYG", "ARS")],
    },
    "uruguay": {
        "name": "Uruguay", "currency": "UYU", "flag": "UY",
        "inbound": [("USD", "UYU"), ("EUR", "UYU"), ("BRL", "UYU"), ("ARS", "UYU")],
        "outbound": [("UYU", "USD"), ("UYU", "EUR"), ("UYU", "BRL"), ("UYU", "ARS")],
    },
    "chile": {
        "name": "Chile", "currency": "CLP", "flag": "CL",
        "inbound": [("USD", "CLP"), ("EUR", "CLP")],
        "outbound": [("CLP", "USD")],
    },
    "peru": {
        "name": "Peru", "currency": "PEN", "flag": "PE",
        "inbound": [("USD", "PEN"), ("EUR", "PEN")],
        "outbound": [("PEN", "USD")],
    },
    "egypt": {
        "name": "Egypt", "currency": "EGP", "flag": "EG",
        "inbound": [("USD", "EGP"), ("EUR", "EGP"), ("GBP", "EGP")],
        "outbound": [],
    },
}

# ── Currency display names ────────────────────────────────────────────────────

CURRENCY_NAMES: dict[str, str] = {
    "USD": "US Dollar", "EUR": "Euro", "GBP": "British Pound", "CAD": "Canadian Dollar",
    "AED": "UAE Dirham", "MXN": "Mexican Peso", "BRL": "Brazilian Real",
    "INR": "Indian Rupee", "PHP": "Philippine Peso", "NGN": "Nigerian Naira",
    "COP": "Colombian Peso", "PKR": "Pakistani Rupee", "BDT": "Bangladeshi Taka",
    "KES": "Kenyan Shilling", "GHS": "Ghanaian Cedi", "TRY": "Turkish Lira",
    "HKD": "Hong Kong Dollar", "SGD": "Singapore Dollar", "IDR": "Indonesian Rupiah",
    "THB": "Thai Baht", "VND": "Vietnamese Dong", "AUD": "Australian Dollar",
    "CLP": "Chilean Peso", "PEN": "Peruvian Sol", "EGP": "Egyptian Pound",
    "ARS": "Argentine Peso", "JPY": "Japanese Yen", "ZAR": "South African Rand",
    "PYG": "Paraguayan Guaraní", "UYU": "Uruguayan Peso",
}

CURRENCY_COUNTRIES: dict[str, str] = {
    "USD": "the USA", "EUR": "Europe", "GBP": "the UK", "CAD": "Canada",
    "AED": "the UAE", "MXN": "Mexico", "BRL": "Brazil",
    "INR": "India", "PHP": "the Philippines", "NGN": "Nigeria",
    "COP": "Colombia", "PKR": "Pakistan", "BDT": "Bangladesh",
    "KES": "Kenya", "GHS": "Ghana", "TRY": "Turkey",
    "HKD": "Hong Kong", "SGD": "Singapore", "IDR": "Indonesia",
    "THB": "Thailand", "VND": "Vietnam", "AUD": "Australia",
    "CLP": "Chile", "PEN": "Peru", "EGP": "Egypt",
    "ARS": "Argentina", "JPY": "Japan", "ZAR": "South Africa",
    "PYG": "Paraguay", "UYU": "Uruguay",
}

# ── HTML cache ────────────────────────────────────────────────────────────────

_html_cache: dict[str, tuple[float, str]] = {}
CACHE_TTL = REFRESH_INTERVAL_S  # pages follow the rate refresh

# ── Reference provider filter: roles live in routing/roles.py ──────────────────

UMAMI_TAG = '<script defer src="https://stats.ndns.club/script.js" data-website-id="4c7cc1e2-5850-428f-b8dd-9f2af0b5dba2"></script>'


def _is_reference_provider(via: str) -> bool:
    """True for anything that is not a venue (published rates, unclassified sources)."""
    return not is_executable(via)


def _filter_real_edges(edges: list[Edge]) -> list[Edge]:
    """Remove reference-only providers — they should not appear as user-facing routes."""
    return [e for e in edges if not _is_reference_provider(e.via)]


def _cache_get(key: str) -> str | None:
    if key in _html_cache:
        ts, content = _html_cache[key]
        if time.monotonic() - ts < CACHE_TTL:
            return content
        del _html_cache[key]
    return None


# Pages by amount make the set of keys open-ended, so the cache keeps only the newest pages.
CACHE_MAX_PAGES = 400


def _cache_set(key: str, content: str) -> None:
    _html_cache.pop(key, None)  # a rewritten page goes back to the end: dict order is age order
    _html_cache[key] = (time.monotonic(), content)
    while len(_html_cache) > CACHE_MAX_PAGES:
        del _html_cache[next(iter(_html_cache))]


# ── Amounts in a URL ──────────────────────────────────────────────────────────

_AMOUNT_RE = re.compile(r"\d{1,10}(\.\d{1,2})?")


def parse_amount(text: str) -> float | None:
    """The amount of /send/mx/us/mxn/usd/1000, or None when it is not a positive plain number."""
    if not _AMOUNT_RE.fullmatch(text):
        return None
    return float(text) or None


def format_amount(amount: float) -> str:
    """1000 -> '1000', 12.5 -> '12.50', 5000000 -> '5000000' (never '5e+06')."""
    return f"{amount:.0f}" if amount == int(amount) else f"{amount:.2f}"


# ── Shared HTML fragments ─────────────────────────────────────────────────────

COINNECT_LOGO_SVG = (
    '<svg width="32" height="32" viewBox="0 0 44 44" fill="none" stroke="var(--brand,#00705d)" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">'
    '<circle cx="16" cy="22" r="11" stroke-width="2.6"/><circle cx="28" cy="22" r="11" stroke-width="2.6"/>'
    '<path d="M8 22H36M32 18l4 4-4 4" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)


def _hreflang_tags(path: str) -> str:
    """Only declare en + x-default (no false multilingual claims)."""
    return (
        f'  <link rel="alternate" hreflang="en" href="{BASE_URL}{path}">\n'
        f'  <link rel="alternate" hreflang="x-default" href="{BASE_URL}{path}">'
    )


def _base_style() -> str:
    """Same tokens as static/site.css ("Transit map of money", 28-dec-2026); light and dark follow the system."""
    return """
    @import url("/static/fonts/fonts.css");
    :root{--bg:#edf4f8;--panel:#fff;--panel-2:#dfeaf1;--line:#c9d8e2;--text:#0f2438;--dim:#4b6275;--water:#d2e5f0;--brand:#00705d;--brand-ink:#fff;--field:#637b8d;color-scheme:light}
    @media(prefers-color-scheme:dark){:root{--bg:#0a1b2b;--panel:#142c41;--panel-2:#0f2437;--line:#27435a;--text:#edf5fa;--dim:#a6bccc;--water:#081624;--brand:#2fd3b0;--brand-ink:#04231d;--field:#7390a6;color-scheme:dark}}
    *{box-sizing:border-box;margin:0;padding:0}
    body{font-family:"Schibsted Grotesk",system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--text);line-height:1.6}
    a{color:var(--brand);text-underline-offset:3px}
    :focus-visible{outline:3px solid var(--brand);outline-offset:2px;border-radius:8px}
    .topnav{position:sticky;top:0;background:var(--water);display:flex;align-items:center;
             justify-content:space-between;padding:.5rem 1.5rem;z-index:10}
    .logo{display:flex;align-items:center;gap:.5rem;min-height:44px;text-decoration:none;color:var(--text);font-weight:700}
    .cta{display:inline-flex;align-items:center;min-height:44px;text-decoration:none;color:var(--brand-ink);font-size:.9rem;padding:0 1.2rem;
         border-radius:22px;background:var(--brand);font-weight:600}
    .container{max-width:800px;margin:0 auto;padding:1.5rem}
    h1{font-size:2rem;line-height:1.15;letter-spacing:-.02em;font-weight:700;margin-bottom:.5rem;text-wrap:balance}
    h2{font-size:1.4rem;line-height:1.25;font-weight:700;margin:2.25rem 0 .8rem}
    h3{font-size:1.1rem;font-weight:700;margin:1.5rem 0 .5rem}
    p{margin:.5rem 0;color:var(--dim)}
    .subtitle{font-size:1.05rem;color:var(--dim);margin-bottom:1.5rem}
    table{width:100%;border-collapse:collapse;font-size:.9rem;margin:.8rem 0 1.5rem}
    th{background:var(--panel-2);padding:.7rem .8rem;text-align:left;color:var(--dim);font-weight:600;font-size:.82rem}
    th:first-child{border-radius:14px 0 0 14px}th:last-child{border-radius:0 14px 14px 0}
    td{padding:.7rem .8rem;border-bottom:1px solid var(--line);vertical-align:middle}
    .badge{display:inline-block;white-space:nowrap;padding:.2rem .6rem;border-radius:999px;font-size:.75rem;font-weight:600;color:#fff}
    .badge-green{background:#00705d}
    .badge-blue{background:#1f5fe0}
    .badge-gray{background:#566c7e}
    .card{background:var(--panel);border-radius:26px;padding:1.5rem;margin-bottom:1.5rem}
    .card>h2:first-child,.card>h3:first-child{margin-top:0}
    .footer{text-align:center;padding:2rem 1rem;color:var(--dim);font-size:.85rem;margin-top:2rem}
    .breadcrumb{font-size:.85rem;color:var(--dim);margin-bottom:1rem}
    .corridor-link{display:inline-flex;align-items:center;min-height:44px;padding:.3rem 1rem;margin:.25rem;
                   border-radius:22px;text-decoration:none;color:var(--text);font-size:.9rem;font-weight:600;background:var(--panel-2)}
    .corridor-link:hover{color:var(--brand)}
    @media(max-width:600px){h1{font-size:1.6rem}.container{padding:1rem}th,td{padding:.5rem .6rem}.card{padding:1.1rem}table{display:block;overflow-x:auto}}
    """


def _nav_html() -> str:
    return f"""<nav class="topnav">
  <a href="/" class="logo">{COINNECT_LOGO_SVG} Coinnect</a>
  <a href="/" class="cta">Compare rates now</a>
</nav>"""


def _footer_html() -> str:
    alerts_link = '<a href="/alerts">Rate alerts</a> &middot;' if alerts.enabled() else ""
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return f"""<footer class="footer">
  <p>Rates updated every 5 minutes. Last render: {html.escape(now)}</p>
  <p>Mission-driven. No affiliate fees. Open data (CC-BY 4.0).</p>
  <p><a href="/">Home</a> &middot; <a href="/exchanges">Exchanges</a> &middot;
     <a href="/explore">Corridors</a> &middot; <a href="/whitepaper">Whitepaper</a> &middot;
     <a href="/docs">API Docs</a> &middot; {alerts_link}
     <a href="/report">Report a problem</a> &middot; <a href="/sitemap.xml">Sitemap</a></p>
  <p>&copy; {datetime.now(UTC).year} <a href="{BASE_URL}">Coinnect</a> — The open map for global money</p>
</footer>"""


def _country_code_for(currency: str) -> str | None:
    """ISO code of the first country of COUNTRY_DATA that uses this currency."""
    return next((c["flag"].lower() for c in COUNTRY_DATA.values() if c["currency"] == currency), None)


def _amount_links_html(from_c: str, to_c: str, amount: float, default_amount: float,
                       countries: tuple[str, str] | None) -> str:
    """Links to the same corridor for other amounts; empty when a currency has no country page."""
    src, dst = countries or (_country_code_for(from_c), _country_code_for(to_c))
    if not src or not dst:
        return ""
    links = "".join(
        f'<a class="corridor-link" rel="nofollow" href="/send/{src}/{dst}/{from_c.lower()}/{to_c.lower()}/{format_amount(a)}">'
        f"{a:,.0f} {html.escape(from_c)}</a> "
        for a in (default_amount * k for k in (0.2, 1, 2, 10)) if a != amount)
    return f'<div class="card"><h3 style="margin-top:0">Another amount</h3><p>{links}</p></div>'


# ── Corridor page rendering ──────────────────────────────────────────────────

def _by_received(routes: list) -> list:
    """Most money received first: the fee percentage cannot rank routes whose venues put the fee inside the price."""
    return sorted(routes, key=lambda r: (-r.they_receive, r.total_cost_pct))


def _ld(data: dict) -> str:
    """JSON for a <script> block: a "<" in a name can never close the tag."""
    return json.dumps(data).replace("<", "\\u003c")


def _kinds() -> dict[str, str]:
    return {p["name"]: p["kind"] for p in freshness.snapshot()["providers"]}


def _fees_missing(route, kinds: dict[str, str]) -> bool:
    """Exchange routes leave out bank and network fees, so their figure is not what finally arrives.
    A source of unknown kind counts as missing: no claim without the data."""
    kind = route_class(route.steps, kinds)
    return bool(route_terms(route.steps, kind, lambda c: c in FIAT_HUBS)["fees_not_included"])


def _route_rows_html(routes: list, to_currency: str, kinds: dict[str, str], may_badge: bool = True) -> str:
    """Table rows in the order given. The engine's own labels are not shown: "Cheapest" goes to the first row only,
    and only when its figure carries every fee."""
    rows = ""
    for i, r in enumerate(routes):
        via_parts = " &rarr; ".join(html.escape(s.via) for s in r.steps)
        missing = _fees_missing(r, kinds)
        if i == 0 and may_badge and not missing:
            badge = '<span class="badge badge-green">Cheapest</span>'
        else:
            badge = f'<span class="badge badge-gray">Option {i + 1}</span>'
        h = r.total_time_minutes // 60
        m = r.total_time_minutes % 60
        time_str = f"{h}h {m}m" if h else f"{m}m"
        note = '<br><small style="color:var(--dim)">before some fees</small>' if missing else ""
        rows += f"""<tr>
  <td>{badge}</td>
  <td>{via_parts}{note}</td>
  <td style="text-align:right;font-weight:600">{r.total_cost_pct:.2f}%</td>
  <td style="text-align:right">{r.they_receive:,.2f} {html.escape(to_currency)}</td>
  <td style="text-align:right;color:var(--dim)">{time_str}</td>
</tr>"""
    return rows


def render_corridor_page(
    from_c: str, to_c: str, edges: list[Edge], amount: float | None = None,
    countries: tuple[str, str] | None = None,
) -> str:
    """Render a full SSR corridor page for /send/{from}-to-{to}.

    With ``amount`` and ``countries`` (lowercase ISO codes) it is the page of
    /send/mx/us/mxn/usd/1000: same page for that amount, whose canonical URL stays the corridor's.
    """
    from_c = from_c.upper()
    to_c = to_c.upper()
    default_amount = DEFAULT_AMOUNTS.get(from_c, 500)
    amount = amount or default_amount
    from_name = html.escape(CURRENCY_NAMES.get(from_c, from_c))
    to_name = html.escape(CURRENCY_NAMES.get(to_c, to_c))
    from_country = html.escape(CURRENCY_COUNTRIES.get(from_c, from_c))
    to_country = html.escape(CURRENCY_COUNTRIES.get(to_c, to_c))
    path = f"/send/{from_c.lower()}-to-{to_c.lower()}"
    canonical = f"{BASE_URL}{path}"

    # Filter out reference-only providers (CoinGecko, Yadio, etc.)
    edges = _filter_real_edges(edges)

    # Build quote
    result, _ = build_public_quote(edges, from_c, to_c, amount)
    has_routes = bool(result.routes)

    # Build routes table
    if has_routes:
        kinds = _kinds()
        ranked = _by_received(result.routes)
        rows_html = _route_rows_html(ranked, to_c, kinds)
        best = ranked[0]
        fee_note = ", before some fees" if _fees_missing(best, kinds) else ""
        best_cost = f"{best.total_cost_pct:.2f}%"
        best_via = html.escape(" > ".join(s.via for s in best.steps))
        best_receive = f"{best.they_receive:,.2f}"
        table_html = f"""<div class="card">
<h2>Best routes for {format_amount(amount)} {html.escape(from_c)} to {html.escape(to_c)} today</h2>
<table>
  <thead><tr><th>Route</th><th>Path</th><th>Fee</th><th>Recipient gets</th><th>Time</th></tr></thead>
  <tbody>{rows_html}</tbody>
</table>
</div>"""
        meta_desc = (
            f"Send {html.escape(from_c)} to {html.escape(to_c)} cheaply. "
            f"Most received today: via {best_via}{fee_note}. "
            f"{format_amount(amount)} {html.escape(from_c)} = {best_receive} {html.escape(to_c)}. "
            f"Compare {len(result.routes)} routes across crypto, Wise, and remittance providers."
        )
        og_desc = (
            f"Most received: via {best_via}{fee_note}. "
            f"Send {format_amount(amount)} {html.escape(from_c)}, receive {best_receive} {html.escape(to_c)}."
        )
    else:
        table_html = f"""<div class="card">
<h2>Routes for {html.escape(from_c)} to {html.escape(to_c)}</h2>
<p>No live routes available right now. Rates refresh every 5 minutes — check back soon or
<a href="/?from={html.escape(from_c)}&to={html.escape(to_c)}" rel="nofollow">try the interactive search</a>.</p>
</div>"""
        meta_desc = (
            f"Send {html.escape(from_c)} to {html.escape(to_c)} — compare routes across "
            f"crypto exchanges, Wise, and traditional remittance. Updated every 5 minutes."
        )
        og_desc = meta_desc
        best_cost = "N/A"
        fee_note = ""
        best_receive = "N/A"

    # JSON-LD structured data
    json_ld = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": f"Send Money to {CURRENCY_COUNTRIES.get(to_c, to_c)} from {CURRENCY_COUNTRIES.get(from_c, from_c)} — Best {from_c} to {to_c} Rate",
        "description": meta_desc,
        "url": canonical,
        "provider": {
            "@type": "Organization",
            "name": "Coinnect",
            "url": BASE_URL,
        },
        "dateModified": datetime.now(UTC).isoformat(),
    }
    if has_routes:
        json_ld["mainEntity"] = {
            "@type": "FinancialProduct",
            "name": f"{from_c} to {to_c} money transfer",
            "description": f"Compare routes to send {from_c} to {to_c}",
            "feesAndCommissionsSpecification": f"Best route: {best_cost} fee{fee_note}",
        }

    amount_links_html = _amount_links_html(from_c, to_c, amount, default_amount, countries)
    alert_html = (f'\n  Waiting for a better rate? <a href="/alerts?from={html.escape(from_c)}&amp;to={html.escape(to_c)}'
                  f'&amp;amount={format_amount(amount)}" rel="nofollow">Set an alert</a>.') if alerts.enabled() else ""

    # Related corridors
    related = []
    for fc, tc in TOP_CORRIDORS:
        if (fc, tc) != (from_c, to_c):
            related.append((fc, tc))
    related = related[:12]
    related_html = '<div class="card"><h3>Other popular corridors</h3><p>'
    for fc, tc in related:
        slug = f"{fc.lower()}-to-{tc.lower()}"
        related_html += f'<a class="corridor-link" href="/send/{slug}">{fc} &rarr; {tc}</a> '
    related_html += "</p></div>"

    # How it works section
    howto_html = f"""<div class="card">
<h2>How to send {html.escape(from_c)} to {html.escape(to_c)} cheaply</h2>
<ol style="padding-left:1.5rem;color:var(--dim)">
<li style="margin:.5rem 0"><strong>Compare routes above</strong> — Coinnect checks crypto exchanges, Wise, Western Union, and more every 5 minutes.</li>
<li style="margin:.5rem 0"><strong>Pick the cheapest path</strong> — Some routes use crypto as a bridge (e.g. buy USDC, send, sell). Others are direct bank transfers.</li>
<li style="margin:.5rem 0"><strong>Execute it yourself</strong> — Coinnect never touches your money. Follow the step-by-step instructions for your chosen route.</li>
</ol>
<p style="margin-top:.8rem">Coinnect is mission-driven, open-source, and takes no affiliate fees. <a href="/whitepaper">Read the whitepaper</a>.</p>
</div>"""

    now_answer = (f"Right now the most arrives via {best_via}, with a {best_cost} fee{fee_note}." if has_routes
                  else "There are no live routes right now.")

    # FAQ section for SEO
    faq_html = f"""<div class="card">
<h2>FAQ: {html.escape(from_c)} to {html.escape(to_c)}</h2>
<h3>What is the cheapest way to send {html.escape(from_c)} to {html.escape(to_c)}?</h3>
<p>It changes every few minutes. {now_answer} Coinnect compares all options automatically.</p>
<h3>Does Coinnect transfer my money?</h3>
<p>No. Coinnect is a comparison engine. It finds the cheapest route and gives you step-by-step instructions to execute it yourself on the actual platforms (Wise, Binance, Coinbase, etc.).</p>
<h3>How often are rates updated?</h3>
<p>Every 5 minutes. Rates are pulled live from 15+ exchanges and remittance providers.</p>
<h3>Is Coinnect free?</h3>
<p>Yes. Free for personal use, no affiliate fees, open source. <a href="/">Use the interactive search</a> for any amount.</p>
</div>"""

    # FAQ JSON-LD
    faq_ld = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": f"What is the cheapest way to send {from_c} to {to_c}?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": f"It changes every few minutes. Coinnect compares all options automatically across crypto exchanges, Wise, and traditional remittance providers. {html.unescape(now_answer)}",
                },
            },
            {
                "@type": "Question",
                "name": "Does Coinnect transfer my money?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": "No. Coinnect is a comparison engine. It finds the cheapest route and gives step-by-step instructions to execute on the actual platforms.",
                },
            },
            {
                "@type": "Question",
                "name": "How often are rates updated?",
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": "Every 5 minutes. Rates are pulled live from 15+ exchanges and remittance providers.",
                },
            },
        ],
    }

    now_dt = datetime.now(UTC)
    now_str = now_dt.strftime("%Y-%m-%d %H:%M UTC")
    now_iso = now_dt.isoformat()

    # Quick answer box (above the fold, before routes table)
    if not has_routes:
        best_via = ""
    if has_routes:
        answer_box = (
            f'<div style="background:var(--panel);border-radius:26px;'
            f'padding:16px 20px;margin-bottom:24px">\n'
            f'  <p style="font-size:18px;font-weight:700;color:var(--text);margin:0">\n'
            f'    Right now the most arrives via {best_via}{fee_note}.\n'
            f'  </p>\n'
            f'  <p style="font-size:14px;color:var(--dim);margin:8px 0 0">\n'
            f'    Send {format_amount(amount)} {html.escape(from_c)}, recipient gets {best_receive} '
            f'{html.escape(to_c)}. Updated {now_str}.\n'
            f'  </p>\n'
            f'</div>'
        )
    else:
        answer_box = ""

    # Methodology section (after routes table)
    methodology_html = (
        '<div class="card">\n'
        '<h2>How we calculate these rates</h2>\n'
        '<p>Coinnect pulls live rates from exchange APIs (Binance, Coinbase, Bitso and others) '
        'every 5 minutes. For providers without live APIs, we use published fee schedules verified '
        'quarterly against World Bank data. Total cost includes exchange rate markup + transfer fees. '
        'Routes are ranked by total cost to the recipient &mdash; never by partnerships or commissions. '
        '<a href="/whitepaper">Read our methodology</a>.</p>\n'
        '</div>'
    )

    # BreadcrumbList JSON-LD
    breadcrumb_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Coinnect", "item": f"{BASE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Send Money", "item": f"{BASE_URL}/send/"},
            {"@type": "ListItem", "position": 3, "name": f"{from_c} to {to_c}", "item": canonical},
        ],
    }

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Send Money to {to_country} from {from_country} — Find the Best {html.escape(from_c)} to {html.escape(to_c)} Rate | Coinnect</title>
  <meta name="description" content="{html.escape(meta_desc)}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{canonical}">
{_hreflang_tags(path)}
  <meta property="og:type" content="website">
  <meta property="og:title" content="Send Money to {to_country} from {from_country} — Best {html.escape(from_c)} to {html.escape(to_c)} Rate">
  <meta property="og:description" content="{html.escape(og_desc)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:site_name" content="Coinnect">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="Send Money to {to_country} from {from_country} — Find the Best Rate">
  <meta name="twitter:description" content="{html.escape(og_desc)}">
  <script type="application/ld+json">{_ld(json_ld)}</script>
  <script type="application/ld+json">{_ld(faq_ld)}</script>
  <script type="application/ld+json">{_ld(breadcrumb_ld)}</script>
  <style>{_base_style()}</style>
  {UMAMI_TAG}
</head>
<body>
{_nav_html()}
<main class="container">
  <nav class="breadcrumb">
    <a href="/">Home</a> &rsaquo; <a href="/send/{from_c.lower()}-to-{to_c.lower()}">Send {html.escape(from_c)} to {html.escape(to_c)}</a>
  </nav>
  <h1>Send Money to {to_country} from {from_country} — Find the Best {html.escape(from_c)} to {html.escape(to_c)} Rate</h1>
  <time datetime="{now_iso}" style="font-size:12px;color:var(--dim)">Last updated: {now_str} &middot; Refreshes every 5 minutes</time>
  <p class="subtitle">Compare the cheapest ways to send money from {from_country} to {to_country}. {html.escape(from_c)} to {html.escape(to_c)} rates updated every 5 minutes across 15+ providers.</p>

  {answer_box}
  {table_html}
  {amount_links_html}
  <p style="font-size:.88rem">Did the provider show you a different price? <a href="/report?from={html.escape(from_c)}&amp;to={html.escape(to_c)}" rel="nofollow">Report a problem</a>.{alert_html}</p>

  <div style="text-align:center;margin:1.5rem 0">
    <a href="/?from={html.escape(from_c)}&to={html.escape(to_c)}&amount={format_amount(amount)}" class="cta" rel="nofollow"
       style="display:inline-block;padding:.7rem 2rem;font-size:1.05rem;border-radius:10px">
      Try it yourself &mdash; search {html.escape(from_c)} &rarr; {html.escape(to_c)}
    </a>
    <p style="font-size:.82rem;color:var(--dim);margin-top:.5rem">Enter any amount. Live results. No sign-up.</p>
  </div>

  {methodology_html}
  {howto_html}
  {faq_html}
  {related_html}

  <div class="card" style="text-align:center">
    <p style="font-size:1.05rem;font-weight:600;margin-bottom:.5rem">Want a custom amount?</p>
    <p><a href="/?from={html.escape(from_c)}&to={html.escape(to_c)}" class="cta" rel="nofollow" style="display:inline-block;padding:.6rem 1.5rem;font-size:1rem">Search {html.escape(from_c)} &rarr; {html.escape(to_c)} on Coinnect</a></p>
  </div>
</main>
{_footer_html()}
</body>
</html>"""


# ── Country page rendering ───────────────────────────────────────────────────

def render_country_page(
    country_slug: str, edges: list[Edge],
) -> str | None:
    """Render a country page for /rates/{country}. Returns None if unknown country."""
    data = COUNTRY_DATA.get(country_slug)
    if not data:
        return None

    country_name = html.escape(data["name"])
    currency = html.escape(data["currency"])
    path = f"/rates/{country_slug}"
    canonical = f"{BASE_URL}{path}"

    # Filter out reference-only providers (CoinGecko, Yadio, etc.)
    edges = _filter_real_edges(edges)

    # Build quotes for all corridors
    kinds = _kinds()
    sections_html = ""

    # Inbound (sending TO this country)
    if data["inbound"]:
        sections_html += f'<h2>Send money to {country_name}</h2>\n'
        for from_c, to_c in data["inbound"]:
            amount = DEFAULT_AMOUNTS.get(from_c, 500)
            result, _ = build_public_quote(edges, from_c, to_c, amount)
            slug = f"{from_c.lower()}-to-{to_c.lower()}"
            sections_html += f'<div class="card">\n'
            sections_html += f'<h3><a href="/send/{slug}" style="color:var(--text);text-decoration:none">{html.escape(from_c)} &rarr; {html.escape(to_c)}</a> <span style="font-weight:400;color:var(--dim);font-size:.85rem">({format_amount(amount)} {html.escape(from_c)})</span></h3>\n'
            if result.routes:
                top3 = _by_received(result.routes)[:3]
                sections_html += '<table><thead><tr><th>Route</th><th>Path</th><th>Fee</th><th>Receives</th><th>Time</th></tr></thead><tbody>'
                sections_html += _route_rows_html(top3, to_c, kinds, may_badge=False)
                sections_html += '</tbody></table>'
                if len(result.routes) > 3:
                    sections_html += f'<p style="font-size:.85rem"><a href="/send/{slug}">See all {len(result.routes)} routes &rarr;</a></p>\n'
            else:
                sections_html += '<p style="color:var(--dim)">No live routes. Check back in a few minutes.</p>\n'
            sections_html += '</div>\n'

    # Outbound (sending FROM this country)
    if data["outbound"]:
        sections_html += f'<h2>Send money from {country_name}</h2>\n'
        for from_c, to_c in data["outbound"]:
            amount = DEFAULT_AMOUNTS.get(from_c, 500)
            result, _ = build_public_quote(edges, from_c, to_c, amount)
            slug = f"{from_c.lower()}-to-{to_c.lower()}"
            sections_html += f'<div class="card">\n'
            sections_html += f'<h3><a href="/send/{slug}" style="color:var(--text);text-decoration:none">{html.escape(from_c)} &rarr; {html.escape(to_c)}</a> <span style="font-weight:400;color:var(--dim);font-size:.85rem">({format_amount(amount)} {html.escape(from_c)})</span></h3>\n'
            if result.routes:
                top3 = _by_received(result.routes)[:3]
                sections_html += '<table><thead><tr><th>Route</th><th>Path</th><th>Fee</th><th>Receives</th><th>Time</th></tr></thead><tbody>'
                sections_html += _route_rows_html(top3, to_c, kinds, may_badge=False)
                sections_html += '</tbody></table>'
                if len(result.routes) > 3:
                    sections_html += f'<p style="font-size:.85rem"><a href="/send/{slug}">See all {len(result.routes)} routes &rarr;</a></p>\n'
            else:
                sections_html += '<p style="color:var(--dim)">No live routes. Check back in a few minutes.</p>\n'
            sections_html += '</div>\n'

    # Related countries
    other_countries = [s for s in COUNTRY_DATA if s != country_slug][:12]
    related_html = '<div class="card"><h3>Other countries</h3><p>'
    for slug in other_countries:
        cname = html.escape(COUNTRY_DATA[slug]["name"])
        related_html += f'<a class="corridor-link" href="/rates/{slug}">{cname}</a> '
    related_html += '</p></div>'

    meta_desc = (
        f"Compare money transfer rates to and from {country_name} ({currency}). "
        f"Live rates updated every 5 minutes across crypto, Wise, and remittance providers."
    )

    now_dt = datetime.now(UTC)
    now_str = now_dt.strftime("%Y-%m-%d %H:%M UTC")
    now_iso = now_dt.isoformat()

    json_ld = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": f"Money Transfer Rates — {data['name']}",
        "description": meta_desc,
        "url": canonical,
        "provider": {
            "@type": "Organization",
            "name": "Coinnect",
            "url": BASE_URL,
        },
        "dateModified": now_iso,
    }

    # Methodology section
    methodology_html = (
        '<div class="card">\n'
        '<h2>How we calculate these rates</h2>\n'
        '<p>Coinnect pulls live rates from exchange APIs (Binance, Coinbase, Bitso and others) '
        'every 5 minutes. For providers without live APIs, we use published fee schedules verified '
        'quarterly against World Bank data. Total cost includes exchange rate markup + transfer fees. '
        'Routes are ranked by total cost to the recipient &mdash; never by partnerships or commissions. '
        '<a href="/whitepaper">Read our methodology</a>.</p>\n'
        '</div>'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Money Transfer Rates — {country_name} ({currency}) | Coinnect</title>
  <meta name="description" content="{html.escape(meta_desc)}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{canonical}">
{_hreflang_tags(path)}
  <meta property="og:type" content="website">
  <meta property="og:title" content="Money Transfer Rates — {country_name} | Coinnect">
  <meta property="og:description" content="{html.escape(meta_desc)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:site_name" content="Coinnect">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="Money Transfer Rates — {country_name} | Coinnect">
  <meta name="twitter:description" content="{html.escape(meta_desc)}">
  <script type="application/ld+json">{_ld(json_ld)}</script>
  <style>{_base_style()}</style>
  {UMAMI_TAG}
</head>
<body>
{_nav_html()}
<main class="container">
  <nav class="breadcrumb">
    <a href="/">Home</a> &rsaquo; <a href="/rates/{country_slug}">Rates: {country_name}</a>
  </nav>
  <h1>Money Transfer Rates: {country_name}</h1>
  <time datetime="{now_iso}" style="font-size:12px;color:var(--dim)">Last updated: {now_str} &middot; Refreshes every 5 minutes</time>
  <p class="subtitle">Live rates for all corridors involving {currency} ({country_name}) — updated every 5 minutes.</p>

  {sections_html}
  {methodology_html}
  {related_html}

  <div class="card" style="text-align:center">
    <p style="font-size:1.05rem;font-weight:600;margin-bottom:.5rem">Need a different corridor?</p>
    <p><a href="/" class="cta" style="display:inline-block;padding:.6rem 1.5rem;font-size:1rem">Search any corridor on Coinnect</a></p>
  </div>
</main>
{_footer_html()}
</body>
</html>"""


# ── Niche pages (generated, rule 13: nothing hand-built) ──────────────────────

NICHE_PAGES = {
    "usd-to-ars-blue-rate-api": "USD to ARS blue rate API",
    "open-source-money-transfer-comparison": "open source money transfer comparison",
}


def _niche_ar_rows(edges: list[Edge]) -> list[tuple[str, float]]:
    """USD->ARS rates from the Argentine reference providers (live numbers from the edges)."""
    rows = [
        (e.via, e.exchange_rate)
        for e in edges
        if e.from_currency == "USD" and e.to_currency == "ARS"
        and e.exchange_rate > 0 and e.via.endswith(" (AR)")
    ]
    return sorted(rows, key=lambda r: r[0])


def _niche_body(slug: str, edges: list[Edge]) -> tuple[str, str]:
    """Return (answer paragraph ~100 words, extra sections html) built only from edges."""
    if slug == "usd-to-ars-blue-rate-api":
        rows = _niche_ar_rows(edges)
        named = {v: r for v, r in rows}
        blue = named.get("Blue market (AR)") or named.get("Dolar Blue (AR)")
        official = named.get("Official (AR)")
        parts = []
        if blue:
            parts.append(f"The USD to ARS blue rate is {blue:,.2f} pesos per US dollar right now")
        else:
            parts.append("The USD to ARS blue rate is not available in the current snapshot")
        if official:
            parts.append(f"the official rate is {official:,.2f}")
        if blue and official and official > 0:
            parts.append(f"a gap of {(blue / official - 1) * 100:.1f}%")
        answer = (
            "; ".join(parts) + ". "
            "Coinnect reads these numbers from public Argentine rate sources and refreshes them every five minutes. "
            "You can fetch the same data as JSON from the Coinnect API without a key: ask the quote endpoint for "
            "the USD to ARS corridor and you get every route, its fee and what the recipient receives. "
            "The blue, official, MEP and CCL figures are reference rates, not transfer services: they show "
            "what the market pays, and no one is promised that price when sending money. Data is open under CC-BY 4.0."
        )
        trs = "".join(
            f"<tr><td>{html.escape(v)}</td><td style=\"text-align:right\">{r:,.2f} ARS</td>"
            f"<td>reference rate</td></tr>" for v, r in rows
        ) or '<tr><td colspan="3">No Argentine reference rates loaded right now.</td></tr>'
        extra = (
            '<div class="card"><h2>Live USD to ARS reference rates</h2>'
            "<table><thead><tr><th>Source</th><th>1 USD =</th><th>Kind</th></tr></thead>"
            f"<tbody>{trs}</tbody></table>"
            '<p>API: <a href="/docs">/docs</a> &middot; <a href="/send/usd-to-ars">USD to ARS routes</a> '
            '&middot; <a href="/rates/argentina">Argentina rates</a></p></div>'
        )
        return answer, extra
    # open-source-money-transfer-comparison
    refs = sorted({e.via for e in edges if _is_reference_provider(e.via)})
    real = sorted({e.via for e in edges if not _is_reference_provider(e.via)})
    corridors = len({(e.from_currency, e.to_currency) for e in edges})
    answer = (
        f"Coinnect is an open source money transfer comparison. Right now it holds {len(edges):,} rates from "
        f"{len(real)} transfer services and exchanges plus {len(refs)} reference sources, covering {corridors:,} "
        "currency pairs. It compares live exchange, P2P and central-bank rates, plus remittance services "
        "estimated from published fees, and ranks every route by what the recipient actually receives. "
        "The code and the data are open (CC-BY 4.0), there are no affiliate fees, and remittance prices "
        "are estimates, never real-time quotes. You can read the source, run it yourself and check any number."
    )
    def _li(names):
        return "".join(f"<li>{html.escape(n)}</li>" for n in names[:60]) or "<li>none loaded</li>"
    extra = (
        '<div class="card"><h2>Reference sources (market and central-bank rates)</h2>'
        f"<ul>{_li(refs)}</ul></div>"
        '<div class="card"><h2>Transfer services and exchanges compared</h2>'
        f"<ul>{_li(real)}</ul>"
        '<p>Remittance services are estimated from published fees, not quoted live.</p></div>'
    )
    return answer, extra


def render_niche_page(slug: str, edges: list[Edge]) -> str | None:
    """Render a generated niche page; the <title> and <h1> equal the query."""
    title = NICHE_PAGES.get(slug)
    if not title:
        return None
    path = f"/{slug}"
    canonical = f"{BASE_URL}{path}"
    answer, extra = _niche_body(slug, edges)
    now = datetime.now(UTC)
    json_ld = {
        "@context": "https://schema.org", "@type": "WebPage", "name": title,
        "description": answer, "url": canonical,
        "provider": {"@type": "Organization", "name": "Coinnect", "url": BASE_URL},
        "dateModified": now.isoformat(),
    }
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(title)}</title>
  <meta name="description" content="{html.escape(answer[:300])}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{canonical}">
{_hreflang_tags(path)}
  <meta property="og:type" content="website">
  <meta property="og:title" content="{html.escape(title)}">
  <meta property="og:description" content="{html.escape(answer[:300])}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:site_name" content="Coinnect">
  <script type="application/ld+json">{_ld(json_ld)}</script>
  <style>{_base_style()}</style>
  {UMAMI_TAG}
</head>
<body>
{_nav_html()}
<main class="container">
  <h1>{html.escape(title)}</h1>
  <time datetime="{now.isoformat()}" style="font-size:12px;color:var(--dim)">Last updated: {now.strftime("%Y-%m-%d %H:%M UTC")}</time>
  <p class="subtitle">{html.escape(answer)}</p>
  {extra}
</main>
{_footer_html()}
</body>
</html>"""


# ── Sitemap generation ────────────────────────────────────────────────────────

SITEMAP_LANGS = ("en", "es", "pt", "fr", "ar", "hi", "bn", "id", "ja", "de", "tl", "vi", "th", "sw", "ur", "zh-CN", "zh-TW")


def generate_sitemap_xml() -> str:
    """Generate a complete sitemap including all corridor and country pages."""
    now = datetime.now(UTC).strftime("%Y-%m-%d")
    urls = []

    # Static pages
    urls.append(("https://coinnect.bot/", "daily", "1.0"))
    for _l in SITEMAP_LANGS[1:]:
        urls.append((f"https://coinnect.bot/?lang={_l}", "daily", "0.9"))
    urls.append(("https://coinnect.bot/sources", "daily", "0.7"))
    urls.append(("https://coinnect.bot/whitepaper", "monthly", "0.8"))
    urls.append(("https://coinnect.bot/docs", "weekly", "0.8"))
    if alerts.enabled():
        urls.append(("https://coinnect.bot/alerts", "monthly", "0.6"))
    urls.append(("https://coinnect.bot/llms.txt", "monthly", "0.5"))

    # Corridor pages
    for from_c, to_c in TOP_CORRIDORS:
        slug = f"{from_c.lower()}-to-{to_c.lower()}"
        urls.append((f"https://coinnect.bot/send/{slug}", "hourly", "0.9"))

    # Country pages
    for country_slug in COUNTRY_DATA:
        urls.append((f"https://coinnect.bot/rates/{country_slug}", "hourly", "0.85"))

    # Country-based corridor pages removed from sitemap — they canonical to /send/{from}-to-{to}
    # and were causing crawl budget waste + content cannibalization.

    for _niche in NICHE_PAGES:
        urls.append((f"https://coinnect.bot/{_niche}", "daily", "0.7"))

    # Exchange directory and profile pages
    urls.append(("https://coinnect.bot/exchanges", "weekly", "0.8"))
    try:
        import json as _json
        _profiles_path = Path(__file__).parent.parent.parent / "data" / "exchange_profiles.json"
        with open(_profiles_path) as _f:
            _exchange_data = _json.load(_f)
        for _ex in _exchange_data.get("exchanges", []):
            if removed.is_removed(_ex["slug"]):
                continue
            urls.append((f"https://coinnect.bot/exchange/{_ex['slug']}", "weekly", "0.7"))
    except Exception:
        pass

    xml_parts = ['<?xml version="1.0" encoding="UTF-8"?>']
    xml_parts.append('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">')
    for loc, freq, priority in urls:
        xml_parts.append(f"  <url>")
        xml_parts.append(f"    <loc>{loc}</loc>")
        xml_parts.append(f"    <lastmod>{now}</lastmod>")
        xml_parts.append(f"    <changefreq>{freq}</changefreq>")
        xml_parts.append(f"    <priority>{priority}</priority>")
        if loc == "https://coinnect.bot/" or loc.startswith("https://coinnect.bot/?lang="):
            for _l in SITEMAP_LANGS:
                _h = "https://coinnect.bot/" if _l == "en" else f"https://coinnect.bot/?lang={_l}"
                xml_parts.append(f'    <xhtml:link rel="alternate" hreflang="{_l}" href="{html.escape(_h)}"/>')
            xml_parts.append('    <xhtml:link rel="alternate" hreflang="x-default" href="https://coinnect.bot/"/>')
        xml_parts.append(f"  </url>")
    xml_parts.append("</urlset>")

    return "\n".join(xml_parts)


# ── Exchange profile data loading ─────────────────────────────────────────────

def _load_exchange_profiles() -> list[dict]:
    """Load exchange profiles from data/exchange_profiles.json."""
    profiles_path = Path(__file__).parent.parent.parent / "data" / "exchange_profiles.json"
    try:
        with open(profiles_path) as f:
            data = json.load(f)
        return data.get("exchanges", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _find_exchange(slug: str) -> dict | None:
    """Find a single exchange by slug."""
    for ex in _load_exchange_profiles():
        if ex["slug"] == slug:
            return ex
    return None


# ── Exchange profile page ─────────────────────────────────────────────────────

# Profile slug -> name its rates carry, where they are not the same word.
_PROFILE_VIA = {"gate-io": "Gate", "ria-money-transfer": "Ria"}


NOT_SHOWN = "Its terms don't let us publish its live rates without permission, so we show none of them."


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _last_verified_html(exchange: dict) -> str:
    """When we last had a price from this provider, and what kind of price it is."""
    from coinnect import freshness

    if removed.is_removed(exchange["slug"]):
        return (f'<div class="card"><h3 style="margin-top:0">Why is there no live price here?</h3><p>{NOT_SHOWN}</p>'
                '<p><a href="/sources#removed">See which companies, with a link to their terms</a></p></div>')
    names = {_plain(_PROFILE_VIA.get(exchange["slug"], n)) for n in (exchange["slug"], exchange["name"])}
    row = next((r for r in freshness.snapshot()["providers"] if _plain(r["name"]) in names), None)
    if row is None:
        text = "No price from this provider since the last restart of our service."
    elif row["kind"] == "live":
        when = row["last_ok"].replace("T", " ").replace("Z", " UTC")
        text = f'Last live price: <time datetime="{row["last_ok"]}">{when}</time>.'
        if row["stale"]:
            text += " It has not answered since then, so we do not show its prices now."
    elif row["kind"] == "fee_table":
        text = ("The exchange rate is live; the fee comes from a table we keep by hand from the published prices. "
                "Confirm it with the provider.")
    else:
        text = ("Estimate, not a live quote: published prices last checked between late 2025 and early 2026, "
                "or the World Bank survey named on the route, on top of today's exchange rate.")
    return (f'<div class="card"><h3 style="margin-top:0">When was this price checked?</h3><p>{text}</p>'
            f'<p style="font-size:.88rem">Coinnect takes no commission from any provider and nobody pays to rank higher. '
            f'<a href="/report?provider={quote(exchange["name"])}" rel="nofollow">Report a problem with this provider</a>.</p></div>')


def generate_exchange_page(slug: str) -> str | None:
    """Render a full SSR exchange profile page for /exchange/{slug}.

    Returns None if the exchange is not found.
    Uses the same design language as corridor/country pages (light mode, inline CSS,
    same nav/footer, Schema.org JSON-LD).
    """
    exchange = _find_exchange(slug)
    if not exchange:
        return None

    name = html.escape(exchange["name"])
    hq = exchange.get("headquarters", {})
    hq_city = html.escape(hq.get("city", ""))
    hq_country = html.escape(hq.get("country", ""))
    hq_str = f"{hq_city}, {hq_country}" if hq_city else ""
    founded = exchange.get("founded", "")
    website = html.escape(exchange.get("website", ""))
    api_docs = html.escape(exchange.get("api_docs", "") or "")
    fee_model = html.escape(exchange.get("fee_model", ""))
    speed = html.escape(exchange.get("speed", ""))
    supported_currencies = exchange.get("supported_currencies", "")
    supported_countries = exchange.get("supported_countries", "")
    status = exchange.get("integration_status", "planned")
    data_source = html.escape(exchange.get("coinnect_data_source", ""))

    # Transfer methods
    methods = exchange.get("transfer_methods", [])
    methods_str = ", ".join(html.escape(m.replace("_", " ").title()) for m in methods)

    # Status badge
    status_map = {
        "live": ("badge-green", "Live on Coinnect"),
        "estimated": ("badge-blue", "Estimated rates"),
        "planned": ("badge-gray", "Planned"),
    }
    badge_cls, badge_label = status_map.get(status, ("badge-gray", "Unknown"))
    gone = removed.is_removed(slug)
    if gone:
        badge_cls, badge_label, data_source = "badge-gray", "No live price", ""

    # Regulation list
    regulated = exchange.get("regulated_in", [])
    regulated_html = ""
    if regulated:
        items = "".join(f"<li>{html.escape(r)}</li>" for r in regulated)
        regulated_html = f'<div class="card"><h3>Regulation &amp; Licenses</h3><ul style="padding-left:1.5rem;color:var(--dim);font-size:.88rem">{items}</ul></div>'

    # Key facts
    facts = exchange.get("interesting_facts", [])
    facts_html = ""
    if facts:
        items = "".join(f"<li style=\"margin:.4rem 0\">{html.escape(f)}</li>" for f in facts)
        facts_html = f'<div class="card"><h3>Key Facts</h3><ul style="padding-left:1.5rem;color:var(--dim);font-size:.88rem">{items}</ul></div>'

    # App store links
    app_stores = exchange.get("app_stores", {})
    app_links_html = ""
    if app_stores:
        links = []
        if app_stores.get("ios"):
            links.append(f'<a href="{html.escape(app_stores["ios"])}" target="_blank" rel="noopener" style="color:var(--brand)">iOS App Store</a>')
        if app_stores.get("android"):
            links.append(f'<a href="{html.escape(app_stores["android"])}" target="_blank" rel="noopener" style="color:var(--brand)">Google Play</a>')
        if links:
            app_links_html = f'<p style="font-size:.88rem;color:var(--dim)">Download: {" &middot; ".join(links)}</p>'

    # API docs link
    api_docs_html = ""
    if api_docs:
        api_docs_html = f'<p style="font-size:.88rem"><span style="color:var(--dim)">API docs:</span> <a href="{api_docs}" target="_blank" rel="noopener" style="color:var(--brand)">{api_docs}</a></p>'

    cta_html = "" if gone else f'''  <div class="card" style="text-align:center">
    <p style="font-size:1.05rem;font-weight:600;margin-bottom:.5rem">See {name} rates on Coinnect</p>
    <p><a href="/" class="cta" style="display:inline-block;padding:.6rem 1.5rem;font-size:1rem">Compare rates now</a></p>
  </div>'''

    path = f"/exchange/{slug}"
    canonical = f"{BASE_URL}{path}"
    meta_desc = (
        f"{exchange['name']} on Coinnect: factual profile, regulation, fees, "
        f"supported currencies, and integration status. Free, neutral, no affiliate fees."
    )

    # JSON-LD
    json_ld = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": exchange["name"],
        "url": exchange.get("website", ""),
        "foundingDate": str(founded),
        "address": {
            "@type": "PostalAddress",
            "addressLocality": hq.get("city", ""),
            "addressCountry": hq.get("country", ""),
        },
    }

    breadcrumb_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Coinnect", "item": f"{BASE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Exchanges", "item": f"{BASE_URL}/exchanges"},
            {"@type": "ListItem", "position": 3, "name": exchange["name"], "item": canonical},
        ],
    }

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{name} — Coinnect Exchange Profile</title>
  <meta name="description" content="{html.escape(meta_desc)}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{canonical}">
{_hreflang_tags(path)}
  <meta property="og:type" content="website">
  <meta property="og:title" content="{name} — Coinnect Exchange Profile">
  <meta property="og:description" content="{html.escape(meta_desc)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:site_name" content="Coinnect">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{name} — Coinnect Exchange Profile">
  <meta name="twitter:description" content="{html.escape(meta_desc)}">
  <script type="application/ld+json">{_ld(json_ld)}</script>
  <script type="application/ld+json">{_ld(breadcrumb_ld)}</script>
  <style>{_base_style()}</style>
  {UMAMI_TAG}
</head>
<body>
{_nav_html()}
<main class="container">
  <nav class="breadcrumb">
    <a href="/">Home</a> &rsaquo; <a href="/exchanges">Exchanges</a> &rsaquo; {name}
  </nav>

  <h1>{name}</h1>
  <p class="subtitle">Founded {founded} &middot; {hq_str}</p>
  <p><span class="badge {badge_cls}">{html.escape(badge_label)}</span>
     <span style="font-size:.78rem;color:var(--dim);margin-left:.5rem">{data_source}</span></p>

  <div class="card" style="display:grid;grid-template-columns:1fr 1fr;gap:1.5rem">
    <div>
      <h3 style="margin-top:0">Supported currencies</h3>
      <p>{supported_currencies}</p>
      <h3>Supported countries</h3>
      <p>{supported_countries}</p>
      <h3>Transfer methods</h3>
      <p>{methods_str or '&mdash;'}</p>
      <h3>Typical speed</h3>
      <p>{speed or '&mdash;'}</p>
    </div>
    <div>
      <h3 style="margin-top:0">Fee model</h3>
      <p>{fee_model or '&mdash;'}</p>
      <h3>Website</h3>
      <p><a href="{website}" target="_blank" rel="noopener" style="color:var(--brand)">{website or '&mdash;'}</a></p>
      {api_docs_html}
      {app_links_html}
    </div>
  </div>

  {_last_verified_html(exchange)}
  {regulated_html}
  {facts_html}

{cta_html}

  <div style="font-size:.78rem;color:var(--dim);margin-top:1.5rem;padding-top:1rem;border-top:1px solid var(--line)">
    <p>This profile contains publicly available, factual information only. Coinnect is not affiliated with,
    endorsed by, or sponsored by {name}. Data sourced from official websites, press releases, and regulatory filings.</p>
  </div>
</main>
{_footer_html()}
</body>
</html>"""


# ── Exchange directory page ───────────────────────────────────────────────────

def generate_exchanges_directory() -> str:
    """Render the /exchanges listing page with all exchange profiles."""
    exchanges = _load_exchange_profiles()
    exchanges_sorted = sorted(exchanges, key=lambda x: x["name"])

    cards_html = ""
    for ex in exchanges_sorted:
        slug = html.escape(ex["slug"])
        name = html.escape(ex["name"])
        status = ex.get("integration_status", "planned")
        hq = ex.get("headquarters", {})
        hq_str = html.escape(f"{hq.get('city', '')}, {hq.get('country', '')}") if hq.get("city") else ""
        founded = ex.get("founded", "")
        currencies = ex.get("supported_currencies", "?")
        countries = ex.get("supported_countries", "?")

        status_map = {
            "live": ("badge-green", "Live"),
            "estimated": ("badge-blue", "Estimated"),
            "planned": ("badge-gray", "Planned"),
        }
        badge_cls, badge_label = status_map.get(status, ("badge-gray", "Unknown"))
        if removed.is_removed(ex["slug"]):
            badge_cls, badge_label = "badge-gray", "No live price"

        cards_html += f"""<a href="/exchange/{slug}" class="corridor-link"
   style="display:block;padding:.8rem 1rem;margin:.4rem 0;border-radius:10px;text-decoration:none">
  <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:.25rem">
    <span style="font-weight:600;color:var(--text);font-size:.92rem">{name}</span>
    <span class="badge {badge_cls}" style="font-size:.68rem">{html.escape(badge_label)}</span>
  </div>
  <p style="font-size:.78rem;color:var(--dim);margin:0">{hq_str} &middot; Founded {founded}</p>
  <p style="font-size:.75rem;color:var(--dim);margin:.2rem 0 0">{currencies} currencies &middot; {countries} countries</p>
</a>"""

    path = "/exchanges"
    canonical = f"{BASE_URL}{path}"
    meta_desc = (
        "Factual profiles of money transfer providers and exchanges on Coinnect. "
        "Neutral, no affiliate fees, open data."
    )

    json_ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": "Exchange Directory",
        "description": meta_desc,
        "url": canonical,
        "provider": {
            "@type": "Organization",
            "name": "Coinnect",
            "url": BASE_URL,
        },
    }

    breadcrumb_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Coinnect", "item": f"{BASE_URL}/"},
            {"@type": "ListItem", "position": 2, "name": "Exchanges", "item": canonical},
        ],
    }

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Exchange Directory — Coinnect</title>
  <meta name="description" content="{html.escape(meta_desc)}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{canonical}">
{_hreflang_tags(path)}
  <meta property="og:type" content="website">
  <meta property="og:title" content="Exchange Directory — Coinnect">
  <meta property="og:description" content="{html.escape(meta_desc)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:site_name" content="Coinnect">
  <meta name="twitter:card" content="summary_large_image">
  <script type="application/ld+json">{_ld(json_ld)}</script>
  <script type="application/ld+json">{_ld(breadcrumb_ld)}</script>
  <style>{_base_style()}</style>
  {UMAMI_TAG}
</head>
<body>
{_nav_html()}
<main class="container">
  <nav class="breadcrumb">
    <a href="/">Home</a> &rsaquo; Exchanges
  </nav>

  <h1>Exchange Directory</h1>
  <p class="subtitle">Factual profiles of the providers Coinnect compares. No reviews, no scores, no affiliate fees &mdash; just public data.</p>

  <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:.5rem">
    {cards_html}
  </div>

  <div style="font-size:.78rem;color:var(--dim);margin-top:2rem">
    <p>All information is sourced from official websites, press releases, and regulatory filings.
    Coinnect is not affiliated with any listed provider.</p>
  </div>
</main>
{_footer_html()}
</body>
</html>"""


# ── Country-to-currency mapping (for /send/{from_country}/{to_country}) ───────

COUNTRY_TO_SLUG: dict[str, str] = {}
for _slug, _cdata in COUNTRY_DATA.items():
    # Build mapping from various name forms to country slug
    # e.g. "united-states" -> "usa", "mexico" -> "mexico"
    COUNTRY_TO_SLUG[_slug] = _slug
    # Also add kebab-case version of the full name
    _kebab = _cdata["name"].lower().replace(" ", "-")
    COUNTRY_TO_SLUG[_kebab] = _slug
    # ISO code: /send/mx/us, /mx
    COUNTRY_TO_SLUG[_cdata["flag"].lower()] = _slug

COUNTRY_CODES: dict[str, str] = {c["flag"].lower(): slug for slug, c in COUNTRY_DATA.items()}


def resolve_country_corridor(from_country: str, to_country: str) -> tuple[str, str] | None:
    """Resolve country slugs to a (from_currency, to_currency) pair.

    Accepts both country data keys ('usa', 'mexico') and kebab-case names
    ('united-states', 'south-africa').
    Returns None if either country is unknown.
    """
    from_slug = COUNTRY_TO_SLUG.get(from_country.lower())
    to_slug = COUNTRY_TO_SLUG.get(to_country.lower())
    if not from_slug or not to_slug:
        return None
    from_data = COUNTRY_DATA[from_slug]
    to_data = COUNTRY_DATA[to_slug]
    from_currency = from_data["currency"]
    to_currency = to_data["currency"]
    return (from_currency, to_currency)


# ── Forms: /report and /alerts ────────────────────────────────────────────────

_FORM_STYLE = """
    label{display:block;margin:1rem 0 .3rem;font-weight:600}
    input{width:100%;min-height:44px;padding:.5rem .75rem;border:1px solid var(--field);border-radius:22px;font-size:1rem;background:var(--panel);color:var(--text)}
    input:focus-visible,button:focus-visible{outline:3px solid var(--brand);outline-offset:2px}
    button{margin-top:1.25rem;min-height:44px;padding:0 1.5rem;border:0;border-radius:22px;background:var(--brand);color:var(--brand-ink);font-size:1rem;font-weight:600;cursor:pointer}
    button:disabled{opacity:.6}
"""


def _form_fields(fields: tuple[tuple[str, str, str], ...]) -> str:
    return "".join(f'<label for="{i}">{label}</label><input id="{i}" name="{i}" {attrs}>' for i, label, attrs in fields)


# ── Report a problem ──────────────────────────────────────────────────────────

def render_report_page() -> str:
    """/report: the price a person really saw, sent to POST /v1/verify; anything else goes to the public issue list."""
    fields = _form_fields((
        ("provider", "Provider", 'required maxlength="100" autocomplete="off" placeholder="Wise, Bitso, Remitly"'),
        ("from", "Currency you send", 'required maxlength="10" autocomplete="off" placeholder="USD"'),
        ("to", "Currency they receive", 'required maxlength="10" autocomplete="off" placeholder="MXN"'),
        ("rate", "Exchange rate the provider showed", 'required type="number" step="any" min="0" inputmode="decimal"'),
        ("fee", "Fee in percent, if you know it", 'type="number" step="any" min="0" inputmode="decimal"'),
    ))
    desc = "Tell Coinnect when a price is wrong: the provider, the currencies and the rate you really saw. No account needed."
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Report a problem | Coinnect</title>
  <meta name="description" content="{desc}">
  <meta name="robots" content="noindex, follow">
  <link rel="canonical" href="{BASE_URL}/report">
  <style>{_base_style()}{_FORM_STYLE}</style>
  {UMAMI_TAG}
</head>
<body>
{_nav_html()}
<main class="container">
  <h1>Report a problem</h1>
  <p class="subtitle">Did the provider show you a different price? Tell us what you saw so we can check ours. No account, no email.</p>
  <form class="card" id="report">
    {fields}
    <button type="submit">Send report</button>
    <p id="result" role="status"></p>
  </form>
  <div class="card">
    <h2 style="margin-top:0">Something else is wrong</h2>
    <p>For a broken page or a wrong text, <a href="https://github.com/coinnect-dev/coinnect/issues">open an issue</a> (it is public).
    To ask for a new provider or route, use <a href="/suggest">suggestions</a>.</p>
  </div>
</main>
{_footer_html()}
<script>
(function () {{
  var form = document.getElementById('report'), out = document.getElementById('result'), send = form.querySelector('button');
  var asked = new URLSearchParams(location.search);
  ['provider', 'from', 'to'].forEach(function (k) {{ if (asked.get(k)) form.elements[k].value = asked.get(k); }});
  form.addEventListener('submit', async function (ev) {{
    ev.preventDefault();
    var v = function (k) {{ return form.elements[k].value.trim(); }};
    send.disabled = true; out.textContent = 'Sending...';
    try {{
      var r = await fetch('/v1/verify', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{
        provider: v('provider'), from_currency: v('from').toUpperCase(), to_currency: v('to').toUpperCase(),
        rate: Number(v('rate')), fee_pct: v('fee') ? Number(v('fee')) : null }}) }});
      var d = await r.json().catch(function () {{ return {{}}; }});
      if (r.ok) {{ out.textContent = 'Thank you. We received your report.'; form.reset(); }}
      else out.textContent = typeof d.detail === 'string' ? d.detail : 'We could not save the report. Check the fields and try again.';
    }} catch (e) {{ out.textContent = 'We could not send the report. Check your connection and try again.'; }}
    send.disabled = false;
  }});
}})();
</script>
</body>
</html>"""


# ── Rate alerts ───────────────────────────────────────────────────────────────

def render_alerts_page() -> str:
    """/alerts: ask for one webhook call when a corridor reaches a rate (POST /v1/alerts)."""
    fields = _form_fields((
        ("from", "Currency you send", 'required maxlength="10" autocomplete="off" placeholder="USD"'),
        ("to", "Currency they receive", 'required maxlength="10" autocomplete="off" placeholder="MXN"'),
        ("amount", "Amount you send", 'required type="number" step="any" min="0" inputmode="decimal" placeholder="500"'),
        ("rate", "Tell me when 1 unit gives at least, after all fees", 'required type="number" step="any" min="0" inputmode="decimal"'),
        ("url", "Your webhook address (https)", 'required type="url" maxlength="500" pattern="https://.*" autocomplete="off" placeholder="https://"'),
    ))
    desc = "Get one webhook call when a currency route reaches the rate you want. No account and no email."
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Rate alerts by webhook | Coinnect</title>
  <meta name="description" content="{desc}">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{BASE_URL}/alerts">
  <meta property="og:title" content="Rate alerts by webhook | Coinnect">
  <meta property="og:description" content="{desc}">
  <meta property="og:url" content="{BASE_URL}/alerts">
  <style>{_base_style()}{_FORM_STYLE}</style>
  {UMAMI_TAG}
</head>
<body>
{_nav_html()}
<main class="container">
  <h1>Rate alerts</h1>
  <p class="subtitle">We call your webhook once when the best route gives the rate you want. No account and no email.</p>
  <form class="card" id="alert">
    {fields}
    <button type="submit">Create alert</button>
    <p id="result" role="status"></p>
    <button type="button" id="cancel" hidden>Cancel this alert</button>
  </form>
  <div class="card">
    <h2 style="margin-top:0">What your address must do</h2>
    <p>First we send <code>{{"type": "challenge", "challenge": "..."}}</code>. Answer with status 200 and that same value in the text,
    so we know the address is yours. Automation tools such as n8n or Make can do it.</p>
    <p>When the rate is reached we send <code>{{"type": "rate_alert", "from", "to", "amount", "rate", "via", "link"}}</code> once.</p>
    <h3>What we keep</h3>
    <p>The address, the currencies, the amount and the rate, until the alert is delivered, you cancel it, or 90 days pass. Then we delete it.</p>
    <p>For programs: <code>POST /v1/alerts</code> in the <a href="/docs">API documentation</a>.</p>
  </div>
</main>
{_footer_html()}
<script>
(function () {{
  var form = document.getElementById('alert'), out = document.getElementById('result');
  var send = form.querySelector('button[type=submit]'), cancel = document.getElementById('cancel'), id = null;
  var asked = new URLSearchParams(location.search);
  ['from', 'to', 'amount'].forEach(function (k) {{ if (asked.get(k)) form.elements[k].value = asked.get(k); }});
  form.addEventListener('submit', async function (ev) {{
    ev.preventDefault();
    var v = function (k) {{ return form.elements[k].value.trim(); }};
    send.disabled = true; cancel.hidden = true; out.textContent = 'Checking your address...';
    try {{
      var r = await fetch('/v1/alerts', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({{
        from_currency: v('from'), to_currency: v('to'), amount: Number(v('amount')), rate: Number(v('rate')), webhook_url: v('url') }}) }});
      var d = await r.json().catch(function () {{ return {{}}; }});
      if (r.ok) {{ id = d.id; cancel.hidden = false; out.textContent = 'Alert created. It ends on ' + d.expires_at.slice(0, 10) + '. To cancel it later, keep this id: ' + id; }}
      else out.textContent = typeof d.detail === 'string' ? d.detail : 'We could not create the alert. Check the fields and try again.';
    }} catch (e) {{ out.textContent = 'We could not create the alert. Check your connection and try again.'; }}
    send.disabled = false;
  }});
  cancel.addEventListener('click', async function () {{
    var r = await fetch('/v1/alerts/' + encodeURIComponent(id), {{ method: 'DELETE' }}).catch(function () {{ return null; }});
    if (r && (r.ok || r.status === 404)) {{ cancel.hidden = true; out.textContent = 'Alert cancelled.'; }}
    else out.textContent = 'We could not cancel the alert. Try again.';
  }});
}})();
</script>
</body>
</html>"""
