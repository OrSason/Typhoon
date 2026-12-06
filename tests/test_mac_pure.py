"""Tests for the macOS port's pure parts (no pyobjc needed)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typhoon import autostart, layout, mac_keys  # noqa: E402


def test_parse_modifier_only_hotkey():
    assert mac_keys.parse_hotkey("ctrl+alt+cmd") == (frozenset({"ctrl", "alt", "cmd"}), None)


def test_windows_hotkey_names_map_to_mac():
    mods, key = mac_keys.parse_hotkey("ctrl+alt+windows")
    assert mods == {"ctrl", "alt", "cmd"} and key is None


def test_parse_hotkey_with_key():
    assert mac_keys.parse_hotkey("Control+Option+Space") == (frozenset({"ctrl", "alt"}), "space")


def test_parse_rejects_unknown_and_double_keys():
    with pytest.raises(ValueError):
        mac_keys.parse_hotkey("ctrl+bogus")
    with pytest.raises(ValueError):
        mac_keys.parse_hotkey("ctrl+a+b")


def test_format_roundtrip_and_display():
    hk = mac_keys.format_hotkey({"cmd", "ctrl", "alt"}, None)
    assert hk == "ctrl+alt+cmd"
    assert mac_keys.parse_hotkey(hk)[0] == {"ctrl", "alt", "cmd"}
    assert mac_keys.display_hotkey("ctrl+alt+cmd") == "⌃⌥⌘"
    assert mac_keys.display_hotkey("ctrl+alt+space") == "⌃⌥Space"


def test_mods_from_flags():
    flags = mac_keys.FLAG_CTRL | mac_keys.FLAG_CMD | 0x100  # device bits ignored
    assert mac_keys.mods_from_flags(flags) == {"ctrl", "cmd"}


def test_keycode_names_cover_layout_keys():
    names = set(mac_keys.KEYCODE_NAMES.values())
    assert set(layout.EN_TO_HE) <= names


def test_mac_hebrew_geresh_converts_to_w():
    # 'word' typed on the macOS Hebrew layout (W key = geresh).
    assert layout.convert("׳םרג") == "word"


def test_launch_agent_plist_shape():
    plist = autostart.mac_plist(["/usr/bin/open", "-a", "/Applications/Typhoon.app"])
    assert plist["Label"] == autostart.MAC_LABEL
    assert plist["RunAtLoad"] is True
    assert "KeepAlive" not in plist
    assert plist["ProgramArguments"][-1].endswith("Typhoon.app")


def test_app_bundle_detection():
    exe = "/Users/x/Applications/Typhoon.app/Contents/MacOS/Typhoon"
    assert str(autostart.mac_app_bundle(exe)) == "/Users/x/Applications/Typhoon.app"
    assert autostart.mac_app_bundle("/usr/bin/python3") is None


def test_utf16_units_matches_codec():
    for ch in ("a", "ש", "é", "😀", "ab😀"):
        assert mac_keys.utf16_units(ch) == len(ch.encode("utf-16-le")) // 2
