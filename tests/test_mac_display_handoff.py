"""A handed-off display that is already back on must not wedge the monitor hotkey."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS app only")


@pytest.fixture
def app(monkeypatch, tmp_path):
    from typhoon import mac_app, monitor

    state = {"active": [(4, "Redmi"), (1, "Built-in")], "enable_ok": False, "calls": []}

    def fake_set_enabled(display_id, enabled):
        state["calls"].append((display_id, enabled))
        if enabled:
            return state["enable_ok"]
        state["active"] = [d for d in state["active"] if d[0] != display_id]
        return True

    path = tmp_path / "display_off.json"
    monkeypatch.setattr(mac_app, "_HANDED_OFF_PATH", path)
    monkeypatch.setattr(mac_app.karabiner, "recover", lambda _marker: False)
    monkeypatch.setattr(mac_app.mac_display, "set_enabled", fake_set_enabled)
    monkeypatch.setattr(mac_app.mac_display, "active_displays", lambda: list(state["active"]))

    obj = mac_app.TyphoonMacApp.__new__(mac_app.TyphoonMacApp)
    obj.cfg = {"monitor_display": "Redmi", "monitor_return_after": 0}
    obj._handed_off = None
    obj._last_toggle = 0.0
    obj._update_menu = lambda: None
    obj._switch_peripherals = lambda *_a: None
    monitor.save_handed_off(path, 4)
    return obj, state, path, monitor


def test_startup_clears_state_for_a_display_already_on(app):
    obj, state, path, monitor = app
    obj._restore_leftover_display()
    assert obj._handed_off is None
    assert monitor.load_handed_off(path) is None


def test_hotkey_switches_away_after_a_stale_state(app):
    obj, state, path, _monitor = app
    obj._handed_off = 4
    obj._toggle_display()
    assert obj._handed_off is None
    obj._last_toggle = 0.0
    obj._toggle_display()
    assert state["calls"] == [(4, True), (4, False)]
    assert obj._handed_off == 4


def test_failed_enable_of_a_display_still_off_keeps_the_state(app):
    obj, state, path, monitor = app
    state["active"] = [(1, "Built-in")]
    obj._restore_leftover_display()
    assert obj._handed_off == 4
    assert monitor.load_handed_off(path) == 4


def test_successful_enable_clears_the_state(app):
    obj, state, path, monitor = app
    state["active"] = [(1, "Built-in")]
    state["enable_ok"] = True
    obj._restore_leftover_display()
    assert obj._handed_off is None
    assert monitor.load_handed_off(path) is None
