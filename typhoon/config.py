"""Load/save user configuration from ``config.json``.

macOS keeps it in ``~/Library/Application Support/Typhoon`` so the source run
and the ``.app`` share one file. On Windows a source run keeps it next to the
project, and the built ``Typhoon.exe`` keeps it in the ``Typhoon`` folder under ``%APPDATA%``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

IS_MAC = sys.platform == "darwin"

DEFAULTS: dict = {
    # Global hotkey that rewrites the last typed segment. Change it from the
    # tray menu (Hotkey: …) or by editing this value.
    "hotkey": "ctrl+alt+cmd" if IS_MAC else "ctrl+alt+windows",
    # Start with conversion active.
    "enabled": True,
    # Small pause (seconds) between sending backspaces/characters so target
    # apps keep up. Raise it if replacements come out garbled in slow apps.
    "send_delay": 0.005,
    # After fixing text, switch the focused window's input language to match
    # (Hebrew gibberish -> English, and vice-versa). Set false to leave it.
    "switch_language": True,
    # Hotkey that hands a shared monitor to the other computer by cutting this
    # one's display signal (see ``typhoon/monitor.py``). "" turns it off.
    "monitor_hotkey": "ctrl+alt+m",
    # macOS: name of the one display to hand over; "" sleeps every display.
    "monitor_display": "",
    # Seconds until this computer's signal comes back on by itself, so the next
    # switch from the other computer finds a picture here. 0 leaves it off.
    "monitor_return_after": 10,
    # Logitech Easy-Switch channel (1-3) of the other computer; the monitor
    # switch also moves Bluetooth keyboards and mice there. 0 turns it off.
    "logi_switch_to": 0,
    # Hotkey that moves only the keyboards and mice to ``logi_switch_to``,
    # leaving the monitor where it is. "" turns it off.
    "logi_hotkey": "ctrl+alt+n",
    # Pop up "This computer has the controls" for a few seconds when the
    # Logitech keyboard/mouse arrive here (needs ``logi_switch_to``).
    "controls_notice": True,
}


def data_dir(
    platform: str,
    frozen: bool,
    home: Path,
    appdata: str | None,
    source_root: Path,
) -> Path:
    """Where ``config.json`` lives. Pure, so every case is unit-testable."""
    if platform == "darwin":
        return home / "Library" / "Application Support" / "Typhoon"
    if frozen:
        # A one-file exe unpacks into a temp folder that is deleted on exit,
        # and ``__file__`` points inside it — settings saved there never
        # survived a restart. Use the per-user roaming folder instead.
        base = Path(appdata) if appdata else home / "AppData" / "Roaming"
        return base / "Typhoon"
    return source_root


DATA_DIR = data_dir(
    sys.platform,
    bool(getattr(sys, "frozen", False)),
    Path.home(),
    os.environ.get("APPDATA"),
    Path(__file__).resolve().parent.parent,
)

CONFIG_PATH = DATA_DIR / "config.json"


def load() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            # Corrupt/unreadable config: fall back to defaults silently.
            pass
    return cfg


def save(cfg: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(
        json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8"
    )
