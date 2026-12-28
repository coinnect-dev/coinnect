"""Per-source ok/fail counters, kept in history.db so a 7-day error rate survives restarts.

One refresh cycle is one observation per source. A source fails a cycle when it
raises, returns nothing, or serves rates older than its own cache TTL (every
adapter falls back to its last answer when the upstream fails). Only a short
reason code is stored, never an exception message: those can carry URLs with keys
and this is served by the public /v1/providers/status.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import UTC, datetime, timedelta

from coinnect import removed
from coinnect.db import history

logger = logging.getLogger(__name__)

KEEP_DAYS = 30
WINDOW_DAYS = 7

# Sources we stopped calling, and why. They stay listed so the gap is visible.
PAUSED = {
    "Flutterwave": "rates endpoint answers 401 without a key (2026-11-29)",
    "OFX": "rates API needs production access; the sandbox host returned 404 (2026-11-29)",
    "CryptoCompare": "asks for an API key since it moved to CoinDesk Data (2026-12-24)",
    "Remitly (calculator)": "read the provider's website, not an open API: retired (2026-12-24)",
    "Wise (calculator)": "read the provider's website, not an open API: retired (2026-12-24)",
    "TransferGo (calculator)": "read the provider's website, not an open API: retired (2026-12-24)",
    "x-rates.com (calculator)": "read the provider's website, not an open API: retired (2026-12-24)",
}

_SCHEMA = """
    CREATE TABLE IF NOT EXISTS source_health (
        source      TEXT    NOT NULL,
        hour        TEXT    NOT NULL,
        ok          INTEGER NOT NULL DEFAULT 0,
        fail        INTEGER NOT NULL DEFAULT 0,
        last_ok     TEXT,
        last_fail   TEXT,
        last_reason TEXT,
        PRIMARY KEY (source, hour)
    )
"""

# Sources behind a feature flag that is off right now: name -> flag.
_off: dict[str, str] = {}


# How long past its normal life an adapter's last answer may still be used.
MAX_CACHE_OVERRUN_S = 3600


class Cycle:
    """Collects the outcome of each source during one refresh, then saves them together."""

    def __init__(self) -> None:
        self.outcomes: dict[str, str | None] = {}  # name -> failure reason, None = ok

    def observe(self, name: str, edges: list, cache: dict | None = None, ttl: float = 0,
                needs: str | None = None) -> None:
        if needs and not os.environ.get(needs):
            reason = f"not_configured:{needs}"
        elif not edges:
            reason = "no_rates"
        elif cache is not None and time.monotonic() - cache["ts"] > ttl:
            reason = "stale_cache"
        else:
            reason = None
        _off.pop(name, None)
        self.outcomes[name] = reason

    async def watch(self, name: str, call, cache: dict | None = None, ttl: float = 0,
                    needs: str | None = None, flag: tuple[str, bool] | None = None) -> list:
        """Await an adapter call and note how it went. ``flag`` = (env name, is it on)."""
        try:
            edges = await call
        except Exception as e:
            # one broken source must not cost everybody the other rates
            logger.warning(f"source {name} failed: {type(e).__name__}")  # never the message: it can carry a key
            self.outcomes[name] = f"error:{type(e).__name__}"
            return []
        if flag and not flag[1]:
            _off[name] = flag[0]
        else:
            self.observe(name, edges, cache, ttl, needs)
        if edges and cache is not None and time.monotonic() - cache["ts"] > ttl + MAX_CACHE_OVERRUN_S:
            return []  # adapters keep their last answer when the source is down; after an hour it is not a price
        return edges

    def save(self, now: datetime | None = None) -> None:
        """Never lets a database problem break the rate refresh."""
        self._save(self.outcomes, now)

    @staticmethod
    def _save(outcomes: dict[str, str | None], now: datetime | None = None) -> None:
        try:
            record(outcomes, now)
        except Exception as e:
            logger.warning(f"source_health not saved: {e}")


def record(outcomes: dict[str, str | None], now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    hour = now.strftime("%Y-%m-%dT%H")
    conn = history._connect()
    try:
        with conn:
            conn.execute(_SCHEMA)
            conn.executemany(
                """
                INSERT INTO source_health (source, hour, ok, fail, last_ok, last_fail, last_reason)
                VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(source, hour) DO UPDATE SET
                    ok = ok + excluded.ok,
                    fail = fail + excluded.fail,
                    last_ok = COALESCE(excluded.last_ok, last_ok),
                    last_fail = COALESCE(excluded.last_fail, last_fail),
                    last_reason = COALESCE(excluded.last_reason, last_reason)
                """,
                [(name, hour, int(r is None), int(r is not None),
                  stamp if r is None else None, stamp if r is not None else None, r)
                 for name, r in outcomes.items()],
            )
            conn.execute("DELETE FROM source_health WHERE hour < ?",
                         ((now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H"),))
    finally:
        conn.close()


def report(now: datetime | None = None) -> list[dict]:
    """Every known source with its 7-day error rate, including those that never gave an edge."""
    now = now or datetime.now(UTC)
    since = (now - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%dT%H")
    try:
        conn = history._connect()
        try:
            conn.execute(_SCHEMA)
            rows = conn.execute(
                """
                SELECT source, SUM(ok) AS ok, SUM(fail) AS fail, MAX(last_ok) AS last_ok,
                       MAX(last_fail) AS last_fail, MAX(hour || '|' || last_reason) AS reason
                FROM source_health WHERE hour > ? GROUP BY source
                """, (since,)).fetchall()
        finally:
            conn.close()
    except Exception as e:
        logger.warning(f"source_health not read: {e}")
        rows = []

    result = {}
    for r in rows:
        failing = bool(r["last_fail"]) and (r["last_fail"] > (r["last_ok"] or ""))
        result[r["source"]] = {
            "name": r["source"],
            "status": "failing" if failing else "ok",
            "ok_7d": r["ok"],
            "fail_7d": r["fail"],
            "error_rate_7d": round(r["fail"] / (r["ok"] + r["fail"]), 4),
            "last_ok": r["last_ok"],
            "last_fail": r["last_fail"],
            "reason": r["reason"].split("|", 1)[1] if r["reason"] else None,
        }
    paused = {**{n: f"switched off ({flag} not set)" for n, flag in _off.items()}, **PAUSED}
    for name, why in paused.items():
        past = result.get(name, {"name": name, "ok_7d": 0, "fail_7d": 0, "error_rate_7d": None,
                                 "last_ok": None, "last_fail": None})
        result[name] = {**past, "status": "paused", "reason": why}
    return sorted((s for s in result.values() if not removed.is_removed(s["name"])), key=lambda s: s["name"].lower())
