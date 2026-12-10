"""Tests for the "this computer has the controls" watcher (no hardware needed)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typhoon import config, logi  # noqa: E402

KB, MOUSE = "MX_KEYS_B", "MX_Master_3S"
BOTH = frozenset({KB, MOUSE})


def test_startup_is_not_an_arrival():
    w = logi.ArrivalWatch()
    assert w.update(BOTH, 0.0) is False
    assert w.update(BOTH, 1.0) is False


def test_keyboard_back_after_being_away_fires_once():
    w = logi.ArrivalWatch(min_absent=3, cooldown=10)
    w.update(BOTH, 0.0)
    assert w.update(frozenset({MOUSE}), 1.0) is False  # left for the Mac
    assert w.update(frozenset({MOUSE}), 10.0) is False
    assert w.update(BOTH, 15.0) is True  # came back
    assert w.update(BOTH, 16.0) is False


def test_flicker_while_disconnecting_is_not_an_arrival():
    w = logi.ArrivalWatch(min_absent=3)
    w.update(BOTH, 0.0)
    w.update(frozenset({MOUSE}), 1.0)
    assert w.update(BOTH, 2.0) is False  # back after 1 s: a flicker
    assert w.update(frozenset({MOUSE}), 3.0) is False
    assert w.update(BOTH, 8.0) is True  # a real absence of 5 s


def test_mouse_following_keyboard_is_one_notice():
    w = logi.ArrivalWatch(min_absent=3, cooldown=10)
    w.update(BOTH, 0.0)
    w.update(frozenset(), 1.0)
    assert w.update(frozenset({KB}), 20.0) is True
    assert w.update(BOTH, 22.0) is False  # inside the cooldown
    w.update(frozenset(), 40.0)
    assert w.update(BOTH, 50.0) is True  # the next real switch


class FakeHid:
    def __init__(self, frames):
        self.frames = list(frames)
        self.current = self.frames[0]

    def enumerate(self, vid):
        assert vid == logi.LOGITECH_VID
        if self.frames:
            self.current = self.frames.pop(0)
        return [
            # The HID++ long collection counts; other collections do not.
            {"product_string": n, "product_id": 1, "usage_page": logi.HIDPP_USAGE_PAGE,
             "usage": logi.HIDPP_LONG_USAGE}
            for n in self.current
        ] + [{"product_string": "Other", "product_id": 2, "usage_page": 0x01, "usage": 0x06}]


def test_hidpp_names_lists_only_hidpp_collections():
    assert logi.hidpp_names(FakeHid([[KB, MOUSE]])) == BOTH


def test_watch_arrivals_calls_back_on_return():
    frames = [[KB, MOUSE]] + [[MOUSE]] * 5 + [[KB, MOUSE]] * 3
    hid = FakeHid(frames)
    t = {"now": 0.0, "polls": 0}
    fired = []

    def sleep(s):
        t["now"] += s
        t["polls"] += 1

    logi.watch_arrivals(
        lambda: fired.append(t["now"]),
        should_stop=lambda: t["polls"] >= len(frames),
        hid_module=hid,
        clock=lambda: t["now"],
        sleep=sleep,
    )
    assert fired == [6.0]


def test_watch_survives_a_failing_poll():
    class Broken:
        calls = 0

        def enumerate(self, vid):
            Broken.calls += 1
            raise OSError("boom")

    polls = []
    logi.watch_arrivals(lambda: None, should_stop=lambda: len(polls) >= 3,
                        hid_module=Broken(), sleep=polls.append)
    assert Broken.calls == 3


def test_notice_is_on_by_default():
    assert config.DEFAULTS["controls_notice"] is True
