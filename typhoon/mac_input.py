"""Quartz keyboard event tap and synthetic typing for macOS.

The tap lives on the main run loop (driven by the menu-bar app), so its
callback runs on the main thread. Events Typhoon posts carry a marker in
``kCGEventSourceUserData`` and are passed through untouched.
"""

from __future__ import annotations

import logging
import time
from typing import Callable

import Quartz

from .mac_keys import BACKSPACE_KEYCODE, FLAG_ALT, FLAG_CMD, FLAG_CTRL, FLAG_SHIFT

log = logging.getLogger(__name__)

MARKER = 0x54594655  # "TYFU"
_HELD_MASK = FLAG_SHIFT | FLAG_CTRL | FLAG_ALT | FLAG_CMD

KEY_DOWN = Quartz.kCGEventKeyDown
FLAGS_CHANGED = Quartz.kCGEventFlagsChanged
MOUSE_DOWN = (
    Quartz.kCGEventLeftMouseDown,
    Quartz.kCGEventRightMouseDown,
    Quartz.kCGEventOtherMouseDown,
)

# (event_type, keycode, flags, char) -> True to swallow the event.
Handler = Callable[[int, int, int, str], bool]


def input_monitoring_granted(prompt: bool = False) -> bool:
    """Input Monitoring lets Typhoon open the keyboard's HID++ channel."""
    import ctypes
    import ctypes.util

    iokit = ctypes.CDLL(ctypes.util.find_library("IOKit"))
    iokit.IOHIDCheckAccess.argtypes = [ctypes.c_uint32]
    iokit.IOHIDCheckAccess.restype = ctypes.c_uint32
    iokit.IOHIDRequestAccess.argtypes = [ctypes.c_uint32]
    iokit.IOHIDRequestAccess.restype = ctypes.c_bool
    listen_event, granted = 1, 0
    if iokit.IOHIDCheckAccess(listen_event) == granted:
        return True
    return bool(iokit.IOHIDRequestAccess(listen_event)) if prompt else False


def accessibility_trusted(prompt: bool = False) -> bool:
    import HIServices

    opts = {HIServices.kAXTrustedCheckOptionPrompt: bool(prompt)}
    return bool(HIServices.AXIsProcessTrustedWithOptions(opts))


class KeyTap:
    def __init__(self, handler: Handler) -> None:
        self._handler = handler
        self._tap = None
        self._source = None

    @property
    def running(self) -> bool:
        return self._tap is not None

    def start(self) -> bool:
        if self._tap is not None:
            return True
        mask = Quartz.CGEventMaskBit(KEY_DOWN) | Quartz.CGEventMaskBit(FLAGS_CHANGED)
        for t in MOUSE_DOWN:
            mask |= Quartz.CGEventMaskBit(t)
        tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap,
            Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionDefault,
            mask,
            self._callback,
            None,
        )
        if tap is None:
            return False
        source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        Quartz.CFRunLoopAddSource(
            Quartz.CFRunLoopGetMain(), source, Quartz.kCFRunLoopCommonModes
        )
        Quartz.CGEventTapEnable(tap, True)
        self._tap, self._source = tap, source
        return True

    def stop(self) -> None:
        if self._tap is not None:
            Quartz.CGEventTapEnable(self._tap, False)
            Quartz.CFRunLoopRemoveSource(
                Quartz.CFRunLoopGetMain(), self._source, Quartz.kCFRunLoopCommonModes
            )
        self._tap = self._source = None

    def _callback(self, _proxy, event_type, event, _refcon):
        if event_type in (
            Quartz.kCGEventTapDisabledByTimeout,
            Quartz.kCGEventTapDisabledByUserInput,
        ):
            log.warning("event tap disabled (%s), re-enabling", event_type)
            if self._tap is not None:
                Quartz.CGEventTapEnable(self._tap, True)
            return event
        try:
            if (
                Quartz.CGEventGetIntegerValueField(event, Quartz.kCGEventSourceUserData)
                == MARKER
            ):
                return event
            keycode = Quartz.CGEventGetIntegerValueField(
                event, Quartz.kCGKeyboardEventKeycode
            )
            flags = Quartz.CGEventGetFlags(event)
            char = ""
            if event_type == KEY_DOWN:
                _n, char = Quartz.CGEventKeyboardGetUnicodeString(event, 4, None, None)
                char = char or ""
            if self._handler(int(event_type), int(keycode), int(flags), char):
                return None
        except Exception:
            log.exception("key handler failed")
        return event


class Typer:
    """Posts marked synthetic key events that carry no modifier flags."""

    def __init__(self) -> None:
        self._src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStatePrivate)

    def _post(self, event) -> None:
        Quartz.CGEventSetFlags(event, 0)
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGEventSourceUserData, MARKER)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    def backspace(self, count: int, delay: float) -> None:
        for _ in range(count):
            for down in (True, False):
                self._post(
                    Quartz.CGEventCreateKeyboardEvent(self._src, BACKSPACE_KEYCODE, down)
                )
            time.sleep(delay)

    def write(self, text: str, delay: float) -> None:
        for ch in text:
            units = len(ch.encode("utf-16-le")) // 2
            for down in (True, False):
                ev = Quartz.CGEventCreateKeyboardEvent(self._src, 0, down)
                Quartz.CGEventKeyboardSetUnicodeString(ev, units, ch)
                self._post(ev)
            time.sleep(delay)


def wait_modifiers_released(timeout: float = 2.0) -> bool:
    """Block until no modifier key is physically held (or *timeout*)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        flags = Quartz.CGEventSourceFlagsState(Quartz.kCGEventSourceStateHIDSystemState)
        if not flags & _HELD_MASK:
            return True
        time.sleep(0.01)
    return False
