"""Hand a shared monitor to the other computer.

Some monitors (the Redmi 30 HFCW this was written for) ignore DDC/CI
input-select commands: any value just makes them re-scan and settle on the
input that currently has a picture. So instead of telling the monitor where to
go, we cut *this* computer's display signal and let the monitor's own
auto-scan find the other one.

No keyboard/tray imports here, so the helpers stay unit-testable.
"""

from __future__ import annotations

import subprocess
import sys
import time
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


def _windows_display_off() -> bool:
    import ctypes
    from ctypes import wintypes

    post = ctypes.windll.user32.PostMessageW
    post.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    post.restype = wintypes.BOOL
    return bool(post(_HWND_BROADCAST, _WM_SYSCOMMAND, _SC_MONITORPOWER, _POWER_OFF))


def _mac_display_off() -> bool:
    return subprocess.run(["pmset", "displaysleepnow"], check=False).returncode == 0


def display_off(platform: str | None = None) -> bool:
    """Cut this computer's display signal. True if the request was accepted."""
    platform = sys.platform if platform is None else platform
    if platform == "darwin":
        return _mac_display_off()
    if platform == "win32":
        return _windows_display_off()
    return False
