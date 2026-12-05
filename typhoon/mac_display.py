"""Turn one macOS display's signal off and back on, leaving the others alone.

Uses the private ``CGSConfigureDisplayEnabled`` call (what display managers use
to "disconnect" a screen). macOS keeps the change after the process exits,
so the caller must turn the display back on itself. Call from the main thread.
"""

from __future__ import annotations

import ctypes
import ctypes.util

import AppKit

_cg = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))
_cg.CGBeginDisplayConfiguration.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
_cg.CGBeginDisplayConfiguration.restype = ctypes.c_int32
_cg.CGSConfigureDisplayEnabled.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_bool]
_cg.CGSConfigureDisplayEnabled.restype = ctypes.c_int32
_cg.CGCompleteDisplayConfiguration.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
_cg.CGCompleteDisplayConfiguration.restype = ctypes.c_int32
_cg.CGCancelDisplayConfiguration.argtypes = [ctypes.c_void_p]
_cg.CGCancelDisplayConfiguration.restype = ctypes.c_int32

_CONFIGURE_FOR_APP_ONLY = 0  # macOS does not revert this one at exit


def active_displays() -> list[tuple[int, str]]:
    """``[(display_id, name), ...]`` for every display currently showing a picture."""
    return [
        (int(screen.deviceDescription()["NSScreenNumber"]), str(screen.localizedName()))
        for screen in AppKit.NSScreen.screens()
    ]


def set_enabled(display_id: int, enabled: bool) -> bool:
    config = ctypes.c_void_p()
    if _cg.CGBeginDisplayConfiguration(ctypes.byref(config)) != 0:
        return False
    if _cg.CGSConfigureDisplayEnabled(config, display_id, enabled) != 0:
        _cg.CGCancelDisplayConfiguration(config)
        return False
    return _cg.CGCompleteDisplayConfiguration(config, _CONFIGURE_FOR_APP_ONLY) == 0
