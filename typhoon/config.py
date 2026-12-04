"""Load/save user configuration from ``config.json``.

Windows keeps it next to the project; macOS keeps it in
``~/Library/Application Support/Typhoon`` so the source run and the ``.app``
share one file.
"""

from __future__ import annotations

import json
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
}

if IS_MAC:
    DATA_DIR = Path.home() / "Library" / "Application Support" / "Typhoon"
else:
    DATA_DIR = Path(__file__).resolve().parent.parent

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
