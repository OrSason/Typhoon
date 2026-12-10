"""Windows hotkeys that end in a real key, without holding back Ctrl/Alt.

``keyboard.add_hotkey(..., suppress=True)`` registers every modifier of the
hotkey as a *filtered* modifier: from then on each Ctrl/Alt press is blocked
and re-sent later, for every keystroke system-wide. Typhoon's fixer releases
those same modifiers before retyping, so the delayed presses landed in the
middle of the replacement and garbled it (Ctrl+Backspace, Ctrl+letter, AltGr).

Instead, only the hotkey's own key is suppressed (``keyboard.hook_key``), and
only while the hotkey's modifiers are held. Modifiers always pass through
untouched. This module is pure so the decision logic is unit-testable.
"""

from __future__ import annotations

from typing import Callable

MOD_NAMES = frozenset(
    {
        "ctrl", "control", "alt", "alt gr", "altgr", "shift",
        "win", "windows", "cmd", "command",
        "left ctrl", "right ctrl", "left alt", "right alt",
        "left shift", "right shift", "left windows", "right windows",
    }
)

# Config spellings -> the name ``keyboard.is_pressed`` understands.
_MOD_ALIASES = {
    "control": "ctrl",
    "win": "windows",
    "cmd": "windows",
    "command": "windows",
    "altgr": "alt gr",
}


def split_chord(hotkey: str) -> tuple[tuple[str, ...], str] | None:
    """``"ctrl+alt+m"`` -> ``(("ctrl", "alt"), "m")``.

    ``None`` when the hotkey has no real key (modifiers only), more than one
    real key, or several steps (``"ctrl+a, b"``); those keep ``add_hotkey``.
    """
    if "," in hotkey:
        return None
    keys = [k.strip().lower() for k in hotkey.split("+") if k.strip()]
    mods = tuple(_MOD_ALIASES.get(k, k) for k in keys if k in MOD_NAMES)
    main = [k for k in keys if k not in MOD_NAMES]
    if len(main) != 1:
        return None
    return mods, main[0]


class ChordGate:
    """Decides, per event of the chord's key, whether to let it through.

    ``__call__(down)`` returns True to pass the event to the focused app and
    False to swallow it. The down that completes the chord fires ``fire`` once;
    its auto-repeats and the matching key-up are swallowed too, so the app
    never sees a stray key. Every other press of the key passes untouched.
    """

    def __init__(
        self,
        mods: tuple[str, ...],
        is_pressed: Callable[[str], bool],
        fire: Callable[[], None],
    ) -> None:
        self.mods = mods
        self.is_pressed = is_pressed
        self.fire = fire
        self.active = False

    def __call__(self, down: bool) -> bool:
        if down:
            if self.active:
                return False  # auto-repeat of the chord key
            if all(self.is_pressed(m) for m in self.mods):
                self.active = True
                self.fire()
                return False
            return True
        if self.active:
            self.active = False
            return False
        return True
