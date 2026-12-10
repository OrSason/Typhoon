"""Tests for the Windows chord gate (no keyboard hardware needed)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typhoon import chord, config  # noqa: E402


def test_split_chord_letter_hotkeys():
    assert chord.split_chord("ctrl+alt+m") == (("ctrl", "alt"), "m")
    assert chord.split_chord(" Ctrl + Alt + N ") == (("ctrl", "alt"), "n")
    assert chord.split_chord("control+win+space") == (("ctrl", "windows"), "space")


def test_split_chord_leaves_modifier_only_and_multi_step_to_add_hotkey():
    assert chord.split_chord("ctrl+alt+windows") is None
    assert chord.split_chord("ctrl+a, b") is None
    assert chord.split_chord("ctrl+a+b") is None
    assert chord.split_chord("") is None


def test_windows_defaults_route_as_expected():
    assert chord.split_chord("ctrl+alt+windows") is None  # the fix hotkey
    assert chord.split_chord(config.DEFAULTS["monitor_hotkey"]) is not None or \
        config.DEFAULTS["monitor_hotkey"] == ""


class Keys:
    def __init__(self, *held):
        self.held = set(held)

    def __call__(self, name):
        return name in self.held


def make_gate(keys):
    fired = []
    gate = chord.ChordGate(("ctrl", "alt"), keys, lambda: fired.append(1))
    return gate, fired


def test_plain_key_passes_and_does_not_fire():
    gate, fired = make_gate(Keys())
    assert gate(True) is True
    assert gate(False) is True
    assert fired == []


def test_partial_modifiers_pass():
    gate, fired = make_gate(Keys("ctrl"))
    assert gate(True) is True
    assert fired == []


def test_chord_fires_once_and_swallows_repeat_and_release():
    keys = Keys("ctrl", "alt")
    gate, fired = make_gate(keys)
    assert gate(True) is False  # completes the chord
    assert gate(True) is False  # auto-repeat
    assert gate(True) is False
    keys.held.clear()
    assert gate(False) is False  # matching key-up swallowed
    assert fired == [1]
    # Next plain press is untouched again.
    assert gate(True) is True
    assert gate(False) is True
    assert fired == [1]


def test_chord_can_fire_again_after_release():
    gate, fired = make_gate(Keys("ctrl", "alt"))
    gate(True)
    gate(False)
    gate(True)
    gate(False)
    assert fired == [1, 1]
