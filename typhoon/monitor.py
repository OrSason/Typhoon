"""Hand a shared monitor to the other computer.

Some monitors (the Redmi 30 HFCW this was written for) ignore DDC/CI
input-select commands: any value just makes them re-scan and settle on the
input that currently has a picture. So instead of telling the monitor where to
go, we cut *this* computer's display signal and let the monitor's own
auto-scan find the other one.

No keyboard/tray imports here, so the helpers stay unit-testable.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Iterable

DEFAULT_HOTKEY = "ctrl+alt+m"

# Releasing the hotkey counts as input and wakes the display straight back up,
# so callers wait for the keys to come up, then this long, before cutting it.
SETTLE_SECONDS = 0.2

_HWND_BROADCAST = 0xFFFF
_WM_SYSCOMMAND = 0x0112
_SC_MONITORPOWER = 0xF170
_POWER_OFF = 2


def hotkey_keys(hotkey: str) -> list[str]:
    """``"Ctrl + Alt+M"`` -> ``["ctrl", "alt", "m"]``."""
    return [part.strip().lower() for part in hotkey.split("+") if part.strip()]


def wait_released(
    keys: Iterable[str],
    is_pressed: Callable[[str], bool],
    timeout: float = 3.0,
    poll: float = 0.02,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Block until none of *keys* is held. False if *timeout* ran out first."""
    names = list(keys)
    deadline = clock() + timeout
    while any(is_pressed(name) for name in names):
        if clock() >= deadline:
            return False
        sleep(poll)
    return True


def match_display(wanted: str, displays: Iterable[tuple[int, str]]) -> int | None:
    """Id of the display named *wanted* (case-insensitive), else of the only partial match."""
    wanted = wanted.strip().lower()
    if not wanted:
        return None
    displays = list(displays)
    for display_id, name in displays:
        if name.strip().lower() == wanted:
            return display_id
    partial = [display_id for display_id, name in displays if wanted in name.lower()]
    return partial[0] if len(partial) == 1 else None


def save_handed_off(path: Path, display_id: int | None) -> None:
    """Remember which display is off, so a later run can turn it back on."""
    if display_id is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"display_id": display_id}), encoding="utf-8")


def load_handed_off(path: Path) -> int | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("display_id")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _windows_display_off() -> bool:
    import ctypes
    from ctypes import wintypes

    post = ctypes.windll.user32.PostMessageW
    post.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    post.restype = wintypes.BOOL
    return bool(post(_HWND_BROADCAST, _WM_SYSCOMMAND, _SC_MONITORPOWER, _POWER_OFF))


def _mac_display_off() -> bool:
    return subprocess.run(["pmset", "displaysleepnow"], check=False).returncode == 0


def _windows_display_on() -> bool:
    import ctypes

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    es_display_required = 0x00000002
    mouseeventf_move = 0x0001
    kernel32.SetThreadExecutionState(es_display_required)
    user32.mouse_event(mouseeventf_move, 0, 1, 0, 0)
    user32.mouse_event(mouseeventf_move, 0, -1, 0, 0)
    return True


def display_on(platform: str | None = None) -> bool:
    """Wake this computer's display again (Windows; the Mac uses ``mac_display``)."""
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return _windows_display_on()
    return False


def display_off(platform: str | None = None) -> bool:
    """Cut this computer's display signal. True if the request was accepted."""
    platform = sys.platform if platform is None else platform
    if platform == "darwin":
        return _mac_display_off()
    if platform == "win32":
        return _windows_display_off()
    return False
