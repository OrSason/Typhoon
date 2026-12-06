"""macOS key names and hotkey parsing (pure, no pyobjc imports).

Key names are physical keys labelled as on a US/ABC keyboard, so a hotkey like
``ctrl+alt+q`` matches the same key whichever input source is active.
"""

from __future__ import annotations

# Quartz modifier flag masks (kCGEventFlagMask*).
FLAG_SHIFT = 0x00020000
FLAG_CTRL = 0x00040000
FLAG_ALT = 0x00080000
FLAG_CMD = 0x00100000

MOD_FLAGS = {"shift": FLAG_SHIFT, "ctrl": FLAG_CTRL, "alt": FLAG_ALT, "cmd": FLAG_CMD}
MOD_ORDER = ("ctrl", "alt", "shift", "cmd")

MOD_ALIASES = {
    "ctrl": "ctrl", "control": "ctrl", "left ctrl": "ctrl", "right ctrl": "ctrl",
    "alt": "alt", "option": "alt", "opt": "alt", "alt gr": "alt", "altgr": "alt",
    "left alt": "alt", "right alt": "alt",
    "shift": "shift", "left shift": "shift", "right shift": "shift",
    "cmd": "cmd", "command": "cmd", "super": "cmd", "meta": "cmd",
    "win": "cmd", "windows": "cmd", "left windows": "cmd", "right windows": "cmd",
}

# macOS virtual keycodes (ANSI) -> key name.
KEYCODE_NAMES: dict[int, str] = {
    0: "a", 1: "s", 2: "d", 3: "f", 4: "h", 5: "g", 6: "z", 7: "x", 8: "c",
    9: "v", 11: "b", 12: "q", 13: "w", 14: "e", 15: "r", 16: "y", 17: "t",
    18: "1", 19: "2", 20: "3", 21: "4", 22: "6", 23: "5", 24: "=", 25: "9",
    26: "7", 27: "-", 28: "8", 29: "0", 30: "]", 31: "o", 32: "u", 33: "[",
    34: "i", 35: "p", 36: "enter", 37: "l", 38: "j", 39: "'", 40: "k", 41: ";",
    42: "\\", 43: ",", 44: "/", 45: "n", 46: "m", 47: ".", 48: "tab",
    49: "space", 50: "`", 51: "backspace", 53: "esc", 76: "enter",
    96: "f5", 97: "f6", 98: "f7", 99: "f3", 100: "f8", 101: "f9", 103: "f11",
    105: "f13", 107: "f14", 109: "f10", 111: "f12", 113: "f15", 115: "home",
    116: "page up", 117: "delete", 118: "f4", 119: "end", 120: "f2",
    121: "page down", 122: "f1", 123: "left", 124: "right", 125: "down",
    126: "up",
}
KEY_NAMES = frozenset(KEYCODE_NAMES.values())
KEY_ALIASES = {"return": "enter", "escape": "esc", "pause": "f15"}

BACKSPACE_KEYCODE = 51


def mods_from_flags(flags: int) -> frozenset[str]:
    return frozenset(name for name, mask in MOD_FLAGS.items() if flags & mask)


def parse_hotkey(hotkey: str) -> tuple[frozenset[str], str | None]:
    """``"ctrl+alt+space"`` -> ``({"ctrl", "alt"}, "space")``; key is None for modifier-only."""
    mods: set[str] = set()
    key: str | None = None
    for part in (p.strip().lower() for p in hotkey.split("+")):
        if not part:
            continue
        if part in MOD_ALIASES:
            mods.add(MOD_ALIASES[part])
            continue
        part = KEY_ALIASES.get(part, part)
        if part not in KEY_NAMES:
            raise ValueError(f"unknown key in hotkey: {part!r}")
        if key is not None:
            raise ValueError(f"hotkey has more than one non-modifier key: {hotkey!r}")
        key = part
    if not mods and key is None:
        raise ValueError("empty hotkey")
    return frozenset(mods), key


def format_hotkey(mods: frozenset[str] | set[str], key: str | None) -> str:
    parts = [m for m in MOD_ORDER if m in mods]
    if key:
        parts.append(key)
    return "+".join(parts)


def display_hotkey(hotkey: str) -> str:
    """Mac-style label, e.g. ``⌃⌥⌘`` or ``⌃⌥Space``."""
    symbols = {"ctrl": "⌃", "alt": "⌥", "shift": "⇧", "cmd": "⌘"}
    try:
        mods, key = parse_hotkey(hotkey)
    except ValueError:
        return hotkey
    label = "".join(symbols[m] for m in MOD_ORDER if m in mods)
    if key:
        label += key.title() if len(key) > 1 else key.upper()
    return label


def utf16_units(ch: str) -> int:
    """UTF-16 code units in *ch*, without a codec lookup (frozen builds may lack it)."""
    return sum(2 if ord(c) > 0xFFFF else 1 for c in ch)
