"""Rate alerts without an account: one webhook call when a corridor reaches the rate somebody asked for.

The person gives an https address. We call it once with a random challenge and keep the alert only if the
answer contains it, so nobody can point our server at an address they do not control. When the best route
gives the asked rate we call it again and forget the alert. Alerts also end after 90 days or five failed calls.

Off unless COINNECT_ALERTS=1: no page, no endpoint, no call and no table. The first call goes out before the
address is proven, so those calls have their own ceiling per receiving site and for everybody together: many
callers cannot use us to flood somebody else.

The address comes from strangers, so every call is limited: https on port 443, a public IPv4 only (checked on
the address we connect to, not on a second lookup), no redirects, 5 seconds, 4 KB of answer.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import secrets
import socket
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx

from coinnect.db import history

logger = logging.getLogger(__name__)

KEEP_DAYS = 90
MAX_ALERTS = 200         # all together: each corridor and amount is one routing pass (about 50 ms) per refresh
MAX_PER_HOST = 10        # one receiving site
MAX_FAILURES = 5
MAX_CHALLENGES_PER_HOST = 3   # per hour, counted before the call, whoever asks
MAX_CHALLENGES = 30           # per hour, all together
MAX_ANSWER_BYTES = 4096
TIMEOUT_S = 5.0

_SCHEMA = """
    CREATE TABLE IF NOT EXISTS rate_alert (
        id            TEXT PRIMARY KEY,
        from_currency TEXT NOT NULL,
        to_currency   TEXT NOT NULL,
        amount        REAL NOT NULL,
        rate          REAL NOT NULL,
        url           TEXT NOT NULL,
        host          TEXT NOT NULL,
        expires_at    TEXT NOT NULL,
        failures      INTEGER NOT NULL DEFAULT 0
    )
"""


_challenges: list[tuple[float, str]] = []  # (when, host) of the last hour; one process, so memory is enough


def enabled() -> bool:
    return os.environ.get("COINNECT_ALERTS", "") == "1"


class AlertError(ValueError):
    """The alert cannot be kept; the message is safe to show."""


def _db() -> sqlite3.Connection:
    conn = history._connect()
    conn.execute(_SCHEMA)
    return conn


def _stamp(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _host_of(url: str) -> str:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise AlertError("The address is not valid.") from None
    if parts.scheme != "https" or not parts.hostname or port not in (None, 443):
        raise AlertError("The address must start with https:// and use the normal port.")
    if parts.username or parts.password:
        raise AlertError("The address cannot carry a user or a password.")
    try:
        return parts.hostname.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise AlertError("The address is not valid.") from None


async def _public_ip(host: str) -> str:
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, 443, family=socket.AF_INET, type=socket.SOCK_STREAM)
    except OSError:
        raise AlertError("We could not find that address.") from None
    ips = {row[4][0] for row in found}
    if not ips or not all(ipaddress.ip_address(ip).is_global and not ipaddress.ip_address(ip).is_multicast for ip in ips):
        raise AlertError("The address must be on the public internet.")
    return sorted(ips)[0]


async def _call(url: str, payload: dict) -> tuple[int, str]:
    """POST to the exact public IP we checked, with the certificate still verified for the host name."""
    host = _host_of(url)
    ip = await _public_ip(host)
    target = httpx.URL(url).copy_with(host=ip, fragment=None)
    async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False, trust_env=False) as client:
        async with asyncio.timeout(TIMEOUT_S * 2):
            async with client.stream("POST", target, json=payload, extensions={"sni_hostname": host},
                                     headers={"Host": host, "User-Agent": "coinnect-alerts/1 (+https://coinnect.bot/alerts)",
                                              "Accept-Encoding": "identity"}) as answer:
                body = b""
                async for chunk in answer.aiter_raw():
                    body += chunk
                    if len(body) >= MAX_ANSWER_BYTES:
                        break
                return answer.status_code, body[:MAX_ANSWER_BYTES].decode("utf-8", "replace")


def _check_room(conn: sqlite3.Connection, host: str) -> None:
    if conn.execute("SELECT COUNT(*) FROM rate_alert").fetchone()[0] >= MAX_ALERTS:
        raise AlertError("We cannot take more alerts right now. Try again another day.")
    if conn.execute("SELECT COUNT(*) FROM rate_alert WHERE host = ?", (host,)).fetchone()[0] >= MAX_PER_HOST:
        raise AlertError(f"That site already has {MAX_PER_HOST} alerts, the most we keep for one site.")


def _count_challenge(host: str) -> None:
    now = time.monotonic()
    _challenges[:] = [c for c in _challenges if now - c[0] < 3600]
    if len(_challenges) >= MAX_CHALLENGES or sum(h == host for _, h in _challenges) >= MAX_CHALLENGES_PER_HOST:
        raise AlertError("Too many new alerts in the last hour. Try again later.")
    _challenges.append((now, host))


async def create(from_c: str, to_c: str, amount: float, rate: float, url: str) -> dict:
    host = _host_of(url)
    conn = _db()
    try:
        _check_room(conn, host)
    finally:
        conn.close()
    _count_challenge(host)
    challenge = secrets.token_urlsafe(24)
    try:
        status, body = await _call(url, {"type": "challenge", "challenge": challenge})
    except AlertError:
        raise
    except Exception:
        raise AlertError("We could not reach the address.") from None
    if not 200 <= status < 300 or challenge not in body:
        raise AlertError("The address answered, but without the challenge we sent. Return its value in the answer.")
    alert_id = secrets.token_urlsafe(18)
    expires = _stamp(datetime.now(UTC) + timedelta(days=KEEP_DAYS))
    conn = _db()
    try:
        with conn:
            _check_room(conn, host)  # others may have arrived while we waited for the answer
            conn.execute(
                "INSERT INTO rate_alert (id, from_currency, to_currency, amount, rate, url, host, expires_at) "
                "VALUES (?,?,?,?,?,?,?,?)", (alert_id, from_c, to_c, amount, rate, url, host, expires))
    finally:
        conn.close()
    return {"id": alert_id, "from": from_c, "to": to_c, "amount": amount, "rate": rate, "expires_at": expires}


def delete(alert_id: str) -> bool:
    conn = _db()
    try:
        with conn:
            return conn.execute("DELETE FROM rate_alert WHERE id = ?", (alert_id,)).rowcount > 0
    finally:
        conn.close()


def _best_rate(edges: list, from_c: str, to_c: str, amount: float) -> tuple[float, str] | None:
    from coinnect.routing.engine import build_public_quote

    routes = build_public_quote(edges, from_c, to_c, amount)[0].routes
    if not routes:
        return None
    best = max(routes, key=lambda r: r.they_receive)
    return best.they_receive / amount, " > ".join(s.via for s in best.steps)


async def deliver(edges: list, now: datetime | None = None) -> int:
    """Call the address of every alert whose rate is reached. Returns how many were delivered."""
    if not enabled():
        return 0
    conn = _db()
    try:
        with conn:
            conn.execute("DELETE FROM rate_alert WHERE expires_at < ? OR failures >= ?",
                         (_stamp(now or datetime.now(UTC)), MAX_FAILURES))
        rows = conn.execute("SELECT id, from_currency, to_currency, amount, rate, url FROM rate_alert").fetchall()
    finally:
        conn.close()

    quotes: dict[tuple, tuple[float, str] | None] = {}
    due = []
    for alert_id, from_c, to_c, amount, rate, url in rows:
        key = (from_c, to_c, amount)
        if key not in quotes:
            quotes[key] = _best_rate(edges, *key)
        if quotes[key] and quotes[key][0] >= rate:
            due.append((alert_id, url, {"type": "rate_alert", "id": alert_id, "from": from_c, "to": to_c,
                                        "amount": amount, "asked_rate": rate, "rate": round(quotes[key][0], 8),
                                        "via": quotes[key][1],
                                        "link": f"https://coinnect.bot/send/{from_c.lower()}-to-{to_c.lower()}"}))

    slots = asyncio.Semaphore(10)

    async def send(alert_id: str, url: str, payload: dict) -> bool:
        async with slots:
            try:
                status, _ = await _call(url, payload)
                ok = 200 <= status < 300
            except Exception:  # their server, their network: count it and try at the next refresh
                ok = False
        conn = _db()
        try:
            with conn:
                conn.execute("DELETE FROM rate_alert WHERE id = ?" if ok
                             else "UPDATE rate_alert SET failures = failures + 1 WHERE id = ?", (alert_id,))
        finally:
            conn.close()
        return ok

    sent = sum(await asyncio.gather(*(send(*d) for d in due)))
    if due:
        logger.info(f"Rate alerts: {sent} of {len(due)} delivered")
    return sent
