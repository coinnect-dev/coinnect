"""record_snapshot must not INSERT when the quote did not change."""
import sqlite3
from types import SimpleNamespace

from coinnect.db import history


def _route(rank, receive, via="Wise"):
    return SimpleNamespace(
        rank=rank, label=f"r{rank}", total_cost_pct=1.0, total_time_minutes=10,
        they_receive=receive, steps=[SimpleNamespace(via=via)],
    )


def _count(path):
    c = sqlite3.connect(path)
    try:
        return c.execute("SELECT COUNT(*) FROM rate_snapshots").fetchone()[0]
    finally:
        c.close()


def test_identical_snapshot_is_skipped_changed_is_written(tmp_path, monkeypatch):
    db = tmp_path / "h.db"
    monkeypatch.setattr(history, "DB_PATH", db)
    history.init_db()
    routes = [_route(1, 1850.123), _route(2, 1800.0)]
    history._write_snapshot("USD", "MXN", 100.0, routes)
    history._write_snapshot("USD", "MXN", 100.0, [_route(1, 1850.1234), _route(2, 1800.0)])
    assert _count(db) == 1  # equal at 2 decimals
    history._write_snapshot("USD", "MXN", 100.0, [_route(1, 1851.0), _route(2, 1800.0)])
    assert _count(db) == 2
    # other amount is its own key
    history._write_snapshot("USD", "MXN", 200.0, routes)
    assert _count(db) == 3
