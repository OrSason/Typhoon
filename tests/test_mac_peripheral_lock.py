"""The macOS keyboard/mouse switch runs one worker at a time (key repeat fires it again)."""

import contextlib
import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS app only")


@pytest.fixture
def app(monkeypatch):
    from typhoon import mac_app

    calls = []
    entered = threading.Event()
    proceed = threading.Event()

    def fake_switch_all(channel, open_timeout=0.0):
        calls.append(channel)
        entered.set()
        proceed.wait(2)
        return {}

    monkeypatch.setattr(mac_app, "wait_modifiers_released", lambda: True)
    monkeypatch.setattr(mac_app.time, "sleep", lambda _s: None)
    monkeypatch.setattr(mac_app.logi, "keyboard_product_ids", lambda: [])
    monkeypatch.setattr(mac_app.logi, "switch_all", fake_switch_all)
    monkeypatch.setattr(
        mac_app.karabiner, "released", lambda *_a, **_k: contextlib.nullcontext(False)
    )

    obj = mac_app.TyphoonMacApp.__new__(mac_app.TyphoonMacApp)
    obj.cfg = {"logi_switch_to": 3}
    obj._switching_peripherals = threading.Lock()
    return obj, calls, entered, proceed


def test_second_press_while_switching_is_ignored(app):
    obj, calls, entered, proceed = app
    first = threading.Thread(target=obj._switch_peripherals_worker)
    first.start()
    assert entered.wait(2)
    obj._switch_peripherals_worker()
    proceed.set()
    first.join(2)
    assert calls == [3]


def test_lock_is_released_after_a_switch(app):
    obj, calls, _entered, proceed = app
    proceed.set()
    obj._switch_peripherals_worker()
    obj._switch_peripherals_worker()
    assert calls == [3, 3]
    assert not obj._switching_peripherals.locked()
