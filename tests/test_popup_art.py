"""Tests for the shared popup card drawing (pure Pillow)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typhoon import logi, popup_art  # noqa: E402


def test_scale_two_doubles_the_height():
    one = popup_art.render(logi.CONTROLS_MESSAGE, logi.CONTROLS_SUBTITLE)
    two = popup_art.render(logi.CONTROLS_MESSAGE, logi.CONTROLS_SUBTITLE, scale=2)
    assert two.height == 2 * one.height
    # Text is hinted per size, so widths differ by a few pixels.
    assert abs(two.width - 2 * one.width) <= 0.03 * two.width


def test_drawn_keyboard_when_no_icon_font(monkeypatch):
    monkeypatch.setattr(popup_art, "ICON_FONTS", ())
    badge = popup_art._badge(popup_art.BADGE * 2)
    c = badge.width // 2
    whites = sum(
        1 for x in range(c - 20, c + 20) for y in range(c - 12, c + 12)
        if badge.getpixel((x, y))[:3] == (255, 255, 255)
    )
    assert whites > 50


def test_alpha_fades_in_holds_and_ends():
    a = popup_art.alpha_at
    assert a(0.0, 4) == 0
    assert a(1.0, 4) == 255
    assert a(4 + popup_art.FADE_OUT + 0.01, 4) is None
