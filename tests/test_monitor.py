"""Tests for the monitor-switch helpers (no keyboard/tray hardware needed).

``display_off`` itself is only checked for dispatch: actually calling it would
blank the screen of whoever runs the tests.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typhoon import config, monitor  # noqa: E402


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = 0

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps += 1
        self.now += seconds


def test_hotkey_keys_splits_and_normalises():
    assert monitor.hotkey_keys("Ctrl + Alt+M") == ["ctrl", "alt", "m"]
    assert monitor.hotkey_keys("") == []


def test_default_hotkey_is_in_config_defaults():
    assert config.DEFAULTS["monitor_hotkey"] == monitor.DEFAULT_HOTKEY


def test_wait_released_returns_at_once_when_nothing_held():
    fake = FakeClock()
    assert monitor.wait_released(["ctrl", "m"], lambda _k: False, clock=fake.clock, sleep=fake.sleep)
    assert fake.sleeps == 0


def test_wait_released_waits_for_every_key():
    fake = FakeClock()
    # ctrl comes up after 0.1s, m only after 0.3s: must wait for the later one.
    release_at = {"ctrl": 0.1, "m": 0.3}
    ok = monitor.wait_released(
        release_at, lambda k: fake.now < release_at[k], clock=fake.clock, sleep=fake.sleep
    )
    assert ok
    assert fake.now >= 0.3


def test_wait_released_gives_up_after_timeout():
    fake = FakeClock()
    ok = monitor.wait_released(
        ["m"], lambda _k: True, timeout=1.0, clock=fake.clock, sleep=fake.sleep
    )
    assert ok is False
    assert 1.0 <= fake.now < 1.1


def test_display_off_dispatches_by_platform():
    calls = []
    saved = monitor._windows_display_off, monitor._mac_display_off
    monitor._windows_display_off = lambda: calls.append("win") or True
    monitor._mac_display_off = lambda: calls.append("mac") or True
    try:
        assert monitor.display_off("win32") is True
        assert monitor.display_off("darwin") is True
        assert monitor.display_off("linux") is False
    finally:
        monitor._windows_display_off, monitor._mac_display_off = saved
    assert calls == ["win", "mac"]


if __name__ == "__main__":
    import traceback

    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError:
                failures += 1
                print(f"FAIL {name}")
                traceback.print_exc()
    sys.exit(1 if failures else 0)
