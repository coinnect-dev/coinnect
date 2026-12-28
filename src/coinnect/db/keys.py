"""
API key management — self-serve, userless.

Tiers (per_day / per_hour):
  anonymous  — 20/day,    50/hour   (IP-tracked, no key required)
  free       — 1,000/day,  100/hour (self-serve key, no signup)
  agent      — 5,000/day,  200/hour (bots, AI agents, automated scripts)
  pro        — 50,000/day, 2,000/hour (future)
"""

import hashlib
import ipaddress
import logging
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, UTC
from pathlib import Path

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).parent.parent.parent.parent
DB_PATH = _REPO_ROOT / "data" / "history.db"

TIER_LIMITS: dict[str, dict[str, int]] = {
    "anonymous": {"day": 20,     "hour": 50},
    "free":      {"day": 1_000,  "hour": 100},
    "agent":     {"day": 5_000,  "hour": 200},
    "pro":       {"day": 50_000, "hour": 2_000},
}

# The site's own pages (the home page runs a comparison when it opens) have their own, larger
# allowance, separate from the anonymous API quota. A per-IP limit, a per-IP daily limit and a
# global hourly cap for the whole site keep it abuse-resistant: a script that fakes the browser
# headers gets 120 an hour from one IP, not unlimited, and cannot starve everyone else.
FIRST_PARTY = {"hour": 120, "day": 600, "global_hour": 6_000}

# ── In-memory counters ───────────────────────────────────────────────────────
_day_str:  str = ""
_hour_str: str = ""
_day_counts:  dict[str, int] = {}   # api_key  → requests today
_hour_counts: dict[str, int] = {}   # api_key  → requests this hour
_ip_day:  dict[str, int] = {}       # client_ip → requests today   (anonymous)
_ip_hour: dict[str, int] = {}       # client_ip → requests this hour (anonymous)
_key_tier_cache: dict[str, str] = {}
_fp_day:  dict[str, int] = {}       # client_ip → first-party requests today
_fp_hour: dict[str, int] = {}       # client_ip → first-party requests this hour
_fp_global_hour: int = 0


def _now_day() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _now_hour() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H")


def _reset_if_needed() -> None:
    global _day_str, _hour_str, _fp_global_hour
    d = _now_day()
    h = _now_hour()
    if d != _day_str:
        _day_counts.clear()
        _ip_day.clear()
        _fp_day.clear()
        _day_str = d
        logger.info("Daily rate counters reset")
    if h != _hour_str:
        _hour_counts.clear()
        _ip_hour.clear()
        _fp_hour.clear()
        _fp_global_hour = 0
        _hour_str = h


def _hash_key(api_key: str) -> str:
    """Keys are 192-bit random tokens, so a plain SHA-256 is enough at rest."""
    return "sha256:" + hashlib.sha256(api_key.encode()).hexdigest()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


# ── DB init ──────────────────────────────────────────────────────────────────

def init_keys_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS api_keys (
                api_key     TEXT PRIMARY KEY,
                tier        TEXT NOT NULL DEFAULT 'free',
                created_at  TEXT NOT NULL,
                label       TEXT DEFAULT NULL
            );
            DROP INDEX IF EXISTS idx_api_keys_key;
        """)
        _hash_plaintext_keys(conn)
    _warm_key_cache()
    logger.info("API keys DB ready")


def _hash_plaintext_keys(conn: sqlite3.Connection) -> None:
    """One-way migration of rows stored before keys were hashed. Idempotent."""
    rows = conn.execute("SELECT api_key FROM api_keys WHERE api_key NOT LIKE 'sha256:%'").fetchall()
    for row in rows:
        conn.execute("UPDATE api_keys SET api_key = ? WHERE api_key = ?", (_hash_key(row["api_key"]), row["api_key"]))
    if rows:
        logger.info(f"Hashed {len(rows)} plaintext API keys")


def _warm_key_cache() -> None:
    try:
        with _connect() as conn:
            rows = conn.execute("SELECT api_key, tier FROM api_keys").fetchall()
            for r in rows:
                _key_tier_cache[r["api_key"]] = r["tier"]
        logger.info(f"Key cache warmed: {len(_key_tier_cache)} keys")
    except Exception as e:
        logger.warning(f"Key cache warm failed: {e}")


# ── Key operations ────────────────────────────────────────────────────────────

def create_key(tier: str = "free", label: str | None = None) -> str:
    api_key = f"cn_{secrets.token_urlsafe(24)}"
    now = datetime.now(UTC).isoformat()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO api_keys (api_key, tier, created_at, label) VALUES (?,?,?,?)",
            (_hash_key(api_key), tier, now, label)
        )
    _key_tier_cache[_hash_key(api_key)] = tier
    logger.info(f"New API key created: tier={tier}")
    return api_key


def get_key_tier(api_key: str) -> str | None:
    hashed = _hash_key(api_key)
    if hashed in _key_tier_cache:
        return _key_tier_cache[hashed]
    try:
        with _connect() as conn:
            row = conn.execute(
                "SELECT tier FROM api_keys WHERE api_key = ?", (hashed,)
            ).fetchone()
            if row:
                _key_tier_cache[hashed] = row["tier"]
                return row["tier"]
    except Exception:
        pass
    return None


# ── Rate limiting ─────────────────────────────────────────────────────────────

def check_rate_limit(api_key: str) -> tuple[bool, dict]:
    """
    Check key rate limits (day + hour).
    Returns (allowed, info_dict).
    On failure: info has reason, limit, used, tier.
    """
    _reset_if_needed()
    tier = get_key_tier(api_key)
    if tier is None:
        return False, {"reason": "unknown_key"}
    limits = TIER_LIMITS.get(tier, TIER_LIMITS["free"])
    hashed = _hash_key(api_key)
    day_used  = _day_counts.get(hashed, 0)
    hour_used = _hour_counts.get(hashed, 0)

    if day_used >= limits["day"]:
        return False, {"reason": "daily_limit",  "limit": limits["day"],  "used": day_used,  "tier": tier}
    if hour_used >= limits["hour"]:
        return False, {"reason": "hourly_limit", "limit": limits["hour"], "used": hour_used, "tier": tier}

    _day_counts[hashed]  = day_used  + 1
    _hour_counts[hashed] = hour_used + 1
    return True, {
        "day_used":   day_used  + 1, "day_limit":  limits["day"],
        "hour_used":  hour_used + 1, "hour_limit": limits["hour"],
        "tier": tier,
    }


def check_anonymous(ip: str) -> tuple[bool, dict]:
    """
    Check rate limits for keyless requests by IP.
    Returns (allowed, info_dict).
    """
    _reset_if_needed()
    limits = TIER_LIMITS["anonymous"]
    day_used  = _ip_day.get(ip, 0)
    hour_used = _ip_hour.get(ip, 0)

    if day_used >= limits["day"]:
        return False, {"reason": "daily_limit",  "limit": limits["day"],  "used": day_used,  "tier": "anonymous"}
    if hour_used >= limits["hour"]:
        return False, {"reason": "hourly_limit", "limit": limits["hour"], "used": hour_used, "tier": "anonymous"}

    _ip_day[ip]  = day_used  + 1
    _ip_hour[ip] = hour_used + 1
    return True, {
        "day_used":   day_used  + 1, "day_limit":  limits["day"],
        "hour_used":  hour_used + 1, "hour_limit": limits["hour"],
        "tier": "anonymous",
    }


def get_usage(api_key: str) -> dict:
    _reset_if_needed()
    tier = get_key_tier(api_key)
    if tier is None:
        return {"error": "unknown_key"}
    limits = TIER_LIMITS.get(tier, TIER_LIMITS["free"])
    hashed = _hash_key(api_key)
    day_used  = _day_counts.get(hashed, 0)
    hour_used = _hour_counts.get(hashed, 0)
    return {
        "api_key":         api_key[:8] + "…",
        "tier":            tier,
        "requests_today":  day_used,
        "limit_per_day":   limits["day"],
        "remaining_today": max(0, limits["day"]  - day_used),
        "requests_hour":   hour_used,
        "limit_per_hour":  limits["hour"],
        "remaining_hour":  max(0, limits["hour"] - hour_used),
        "date":            _now_day(),
        "hour":            _now_hour(),
    }


# ── First-party (the site's own pages) and internal callers ──────────────────

_BOT_UA = re.compile(
    r"bot|crawl|spider|python|curl|wget|httpx|go-http|headless|probe|monitor|axios|node-fetch|java/|okhttp|"
    r"scrapy|postman|libwww|aiohttp|requests|koa-", re.I)
_INTERNAL_NETS = tuple(ipaddress.ip_network(n) for n in ("100.64.0.0/10", "127.0.0.0/8", "::1/128", "10.0.0.0/8",
                                                          "192.168.0.0/16", "172.16.0.0/12"))


def is_internal(ip: str) -> bool:
    """Tailnet, loopback and private callers: our own agents and monitors, never a visitor.

    The edge proxy overwrites X-Forwarded-For with the peer it saw, so a request that came in
    over the public site carries a public address here and cannot claim to be internal.
    """
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(a in n for n in _INTERNAL_NETS if n.version == a.version)


def is_first_party(headers) -> bool:
    """A real browser fetching from one of our pages: same-origin fetch metadata (or our own
    Origin/Referer on older browsers) and no tool or crawler user agent. Anything else keeps the
    anonymous API quota. Forgeable by a script, which is why the allowance is capped per IP and
    for the whole site."""
    if _BOT_UA.search(headers.get("user-agent", "") or "") or not headers.get("user-agent"):
        return False
    if headers.get("sec-fetch-site") == "same-origin":
        return True
    for h in ("origin", "referer"):
        v = headers.get(h, "") or ""
        if re.match(r"https://(www\.)?coinnect\.bot(/|$)", v):
            return True
    return False


def check_first_party(ip: str) -> tuple[bool, dict]:
    global _fp_global_hour
    _reset_if_needed()
    hour_used, day_used = _fp_hour.get(ip, 0), _fp_day.get(ip, 0)
    if _fp_global_hour >= FIRST_PARTY["global_hour"]:
        return False, {"reason": "site_busy", "limit": FIRST_PARTY["global_hour"], "tier": "site"}
    if day_used >= FIRST_PARTY["day"]:
        return False, {"reason": "daily_limit", "limit": FIRST_PARTY["day"], "used": day_used, "tier": "site"}
    if hour_used >= FIRST_PARTY["hour"]:
        return False, {"reason": "hourly_limit", "limit": FIRST_PARTY["hour"], "used": hour_used, "tier": "site"}
    _fp_hour[ip], _fp_day[ip] = hour_used + 1, day_used + 1
    _fp_global_hour += 1
    return True, {"tier": "site"}


def seconds_to_reset(reason: str) -> int:
    """Seconds until the counter named by ``reason`` starts again (hour or UTC day)."""
    now = datetime.now(UTC)
    if reason == "daily_limit":
        nxt = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        nxt = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    return max(1, int((nxt - now).total_seconds()))
