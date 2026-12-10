"""Tests for the Windows popup's drawing and fade (no window is opened)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if sys.platform != "win32":
    pytest.skip("Windows-only popup", allow_module_level=True)

from typhoon import logi, popup_win  # noqa: E402


def test_render_has_transparent_corners_and_an_opaque_card():
    img = popup_win.render(logi.CONTROLS_MESSAGE, logi.CONTROLS_SUBTITLE)
    w, h = img.size
    assert img.mode == "RGBA"
    for corner in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
        assert img.getpixel(corner)[3] == 0
    assert img.getpixel((w // 2, h // 2))[3] > 230


def test_longer_text_makes_a_wider_card():
    short = popup_win.render("Hi")
    long = popup_win.render(logi.CONTROLS_MESSAGE, logi.CONTROLS_SUBTITLE)
    assert long.width > short.width


def test_fade_in_hold_fade_out_then_done():
    a = popup_win._alpha_at
    assert a(0.0, 4) == 0
    assert 0 < a(popup_win.FADE_IN / 2, 4) < 255
    assert a(1.0, 4) == 255
    assert 0 < a(4 + popup_win.FADE_OUT / 2, 4) < 255
    assert a(4 + popup_win.FADE_OUT + 0.01, 4) is None
