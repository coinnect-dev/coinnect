"""The language gate: 17 languages, every key translated, selector and hreflang on the home page."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("predeploy_check", Path(__file__).parent.parent / "scripts/predeploy_check.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def test_gate_passes_offline():
    assert gate.check(offline=True) == []


def test_gate_fails_when_a_language_is_dropped(monkeypatch):
    real = gate.langs_in
    monkeypatch.setattr(gate, "langs_in", lambda js: real(js)[:-1])
    assert any("baseline" in p for p in gate.check(offline=True))


def test_home_has_x_default_and_17_alternates():
    home = (gate.STATIC / "home.html").read_text()
    assert home.count('rel="alternate" hreflang=') == 18
