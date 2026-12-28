"""History snapshots must record the public routes, never reference providers."""
import asyncio

from coinnect import main as m
from coinnect.routing.engine import Edge


def test_snapshot_best_via_is_never_a_reference_provider(monkeypatch):
    edges = [
        Edge("USD", "MXN", "Banxico (MX)", 0.0, 0, exchange_rate=18.5),
        Edge("USD", "MXN", "Wise", 0.8, 60, exchange_rate=18.2),
    ]
    monkeypatch.setattr(m, "TRACKED_CORRIDORS", [("USD", "MXN", 100.0)])
    recorded = []

    async def fake_record(f, t, a, routes):
        recorded.append(routes)

    monkeypatch.setattr(m, "record_snapshot", fake_record)
    asyncio.run(m._record_tracked_corridors(edges))
    assert len(recorded) == 1
    vias = {s.via for r in recorded[0] for s in r.steps}
    assert "Banxico (MX)" not in vias
    assert "Wise" in vias


def test_series_note_marks_discontinuity():
    from coinnect.db.history import SERIES_NOTE
    assert SERIES_NOTE["public_routes_since"] == "2026-12-02"
    assert "reference" in SERIES_NOTE["note"]
