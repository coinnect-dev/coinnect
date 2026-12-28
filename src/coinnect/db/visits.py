"""First-party visit counting for the HTML pages: no cookie, no script, no third party.

What is stored per page view (table ``visit_log`` in the same SQLite file as ``search_log``):
  day          UTC date
  visitor      first 16 hex of HMAC-SHA256(key, ip + "|" + user agent); the key is a server-side
               secret (data/visit_salt, never in git) mixed with the calendar month, so the same
               person has the same value for the rest of the month and a different one the next
               month. The IP itself is never written.
  country      two letters from Cloudflare's CF-IPCountry header (no city, no region)
  referrer     the host of the Referer header only, no path, no query ("" when none)
  path         the page path without query string (the entry page when it is the first of the day)
  bot          1 when the user agent looks like a crawler, a tool or one of our own probes
  device       "mobile" or "desktop" from the user agent
Rows older than 100 days are deleted. Nothing here is a cookie or reads the device, so it needs no
banner by itself; what to say about it in the privacy text is the owner's call (docs/ANALYTICS.md).

Limits: a visitor who changes network, browser or month looks new; people behind one shared IP and
the same browser look like one. "Returning" means the same visitor value on 2 or more different
days inside one calendar month.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from coinnect.db.analytics import DB_PATH, _connect

logger = logging.getLogger(__name__)

SALT_PATH = DB_PATH.parent / "visit_salt"
KEEP_DAYS = 100
PAGE_PREFIXES = ("/send/", "/rates/", "/exchange/")
PAGES = {"/", "/sources", "/about", "/privacy", "/whitepaper", "/exchanges", "/explore"}
BOT_RE = re.compile(
    r"bot|crawl|spider|slurp|python|curl|wget|httpx|go-http|headless|probe|monitor|uptime|axios|node-fetch|"
    r"java/|okhttp|scrapy|preview|lighthouse|gptbot|claude|perplexity|bytespider|petalbot|semrush|ahrefs|"
    r"censys|zgrab|libwww|aiohttp|requests|koa-|facebookexternalhit|embedly|\bfetch\b|postman|insomnia",
    re.I)
MOBILE_RE = re.compile(r"mobile|android|iphone|ipad", re.I)


def init() -> None:
    with _connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS visit_log (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                day      TEXT NOT NULL,
                visitor  TEXT NOT NULL,
                country  TEXT NOT NULL DEFAULT '',
                referrer TEXT NOT NULL DEFAULT '',
                path     TEXT NOT NULL,
                bot      INTEGER NOT NULL DEFAULT 0,
                device   TEXT NOT NULL DEFAULT 'desktop'
            );
            CREATE INDEX IF NOT EXISTS idx_visit_day ON visit_log(day);
            CREATE INDEX IF NOT EXISTS idx_visit_visitor ON visit_log(visitor, day);
        """)


def _key(month: str) -> bytes:
    """Server secret mixed with the month. Created on first use, mode 0600."""
    try:
        secret = SALT_PATH.read_bytes()
        if SALT_PATH.stat().st_mode & 0o077:
            SALT_PATH.chmod(0o600)          # an existing file must not be readable by others
    except FileNotFoundError:
        secret = os.urandom(32)
        fd = os.open(SALT_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(secret)
    return hmac.new(secret, month.encode(), hashlib.sha256).digest()


def visitor_id(ip: str, ua: str, month: str) -> str:
    return hmac.new(_key(month), f"{ip}|{ua}".encode(), hashlib.sha256).hexdigest()[:16]


def counts_as_page(path: str) -> bool:
    return path in PAGES or path.startswith(PAGE_PREFIXES)


def record(ip: str, ua: str, country: str | None, referer: str | None, path: str,
           now: datetime | None = None) -> None:
    """Fire-and-forget; never raises into a request."""
    try:
        now = now or datetime.now(UTC)
        host = (urlsplit(referer or "").hostname or "").lower()
        if host in ("coinnect.bot", "www.coinnect.bot"):
            host = ""            # our own navigation is not a referrer
        cc = (country or "").upper()
        cc = cc if re.fullmatch(r"[A-Z]{2}", cc) else ""
        ua = (ua or "")[:300]
        with _connect() as conn:
            conn.execute(
                "INSERT INTO visit_log (day, visitor, country, referrer, path, bot, device) VALUES (?,?,?,?,?,?,?)",
                (now.strftime("%Y-%m-%d"), visitor_id(ip, ua, now.strftime("%Y-%m")), cc, host[:100],
                 path[:200], int(bool(BOT_RE.search(ua)) or not ua), "mobile" if MOBILE_RE.search(ua) else "desktop"))
    except Exception as e:  # pragma: no cover
        logger.debug(f"visit_log insert failed: {e}")


def prune(now: datetime | None = None) -> int:
    cutoff = ((now or datetime.now(UTC)) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    with _connect() as conn:
        return conn.execute("DELETE FROM visit_log WHERE day < ?", (cutoff,)).rowcount


def report(conn: sqlite3.Connection, today: str, windows=(7, 30, 90)) -> dict:
    """Plain numbers per window: visitors, returning (2+ days in one month), new, and where from."""
    conn.row_factory = sqlite3.Row
    out = {}
    for w in windows:
        start = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=w - 1)).strftime("%Y-%m-%d")
        rows = conn.execute(
            "SELECT visitor, day, country, referrer, path, device FROM visit_log "
            "WHERE bot = 0 AND day <= ? ORDER BY day, id", (today,)).fetchall()
        everyone: dict[str, list] = {}
        for r in rows:
            everyone.setdefault(r["visitor"], []).append(r)
        # active in the window; returning = seen on 2+ different days (earlier days count)
        by = {v: [r for r in rs if r["day"] >= start] for v, rs in everyone.items()}
        by = {v: rs for v, rs in by.items() if rs}
        ret = {v for v in by if len({r["day"] for r in everyone[v]}) >= 2}
        def top(key, only=None):
            c: dict[str, int] = {}
            for v, rs in by.items():
                if only is not None and (v in ret) != only:
                    continue
                k = rs[0][key] or "(none)"
                c[k] = c.get(k, 0) + 1
            return sorted(c.items(), key=lambda kv: -kv[1])[:8]
        out[w] = {"from": start, "to": today, "visitors": len(by), "returning": len(ret), "new": len(by) - len(ret),
                  "country": top("country"), "referrer": top("referrer"), "entry_page": top("path"),
                  "returning_country": top("country", True), "returning_referrer": top("referrer", True)}
    return out
