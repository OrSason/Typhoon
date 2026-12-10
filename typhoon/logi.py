"""Move Logitech Easy-Switch keyboards and mice to another computer.

Speaks HID++ 2.0 to Bluetooth devices directly (device index 0xFF) and uses
feature 0x1814 "Change Host", the same command the Easy-Switch button sends.
Channels are 1-based here, as printed on the device.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from typing import Callable

log = logging.getLogger("typhoon")

LOGITECH_VID = 0x046D
HIDPP_USAGE_PAGE = 0xFF43
HIDPP_LONG_USAGE = 0x0202
LONG_REPORT = 0x11
LONG_LEN = 20
DIRECT = 0xFF
SWID = 0x0A
ROOT_INDEX = 0x00
CHANGE_HOST = 0x1814
_ERROR = 0xFF


def build_request(feature_index: int, function: int, params: bytes = b"") -> bytes:
    msg = bytes([LONG_REPORT, DIRECT, feature_index, (function << 4) | SWID]) + params
    return msg.ljust(LONG_LEN, b"\0")


def parse_response(request: bytes, response: bytes) -> tuple[str, bytes] | None:
    """``("ok", payload)`` / ``("error", code)`` if *response* answers *request*, else None."""
    if len(response) < 6 or response[1] != request[1]:
        return None
    if response[2] == _ERROR and response[3] == request[2] and response[4] == request[3]:
        return "error", bytes([response[5]])
    if response[0] == LONG_REPORT and response[2] == request[2] and response[3] == request[3]:
        return "ok", bytes(response[4:])
    return None


def valid_channel(channel) -> int | None:
    try:
        value = int(channel)
    except (TypeError, ValueError):
        return None
    return value if 1 <= value <= 3 else None


CALL_TIMEOUT = 1.5
CALL_ATTEMPTS = 2


def _call(dev, feature_index: int, function: int, params: bytes = b""):
    """A read-only HID++ request, sent again if a Bluetooth device misses it."""
    request = build_request(feature_index, function, params)
    for _ in range(CALL_ATTEMPTS):
        dev.write(request)
        deadline = time.monotonic() + CALL_TIMEOUT
        while time.monotonic() < deadline:
            data = dev.read(64, 200)
            if data:
                answer = parse_response(request, bytes(data))
                if answer is not None:
                    return answer
    return "timeout", b""


def switch_device(dev, channel: int) -> str:
    """Send one opened device to *channel*. Returns what happened, for the log."""
    status, data = _call(dev, ROOT_INDEX, 0, CHANGE_HOST.to_bytes(2, "big"))
    if status != "ok" or not data[0]:
        return f"no change-host feature ({status})"
    index = data[0]
    status, data = _call(dev, index, 0)
    if status != "ok":
        return f"host info {status}"
    hosts, current = data[0], data[1] + 1
    if channel > hosts:
        return f"has only {hosts} channels"
    if current == channel:
        return f"already on channel {channel}"
    dev.write(build_request(index, 1, bytes([channel - 1])))
    return f"channel {current} -> {channel}"


_shared_ready = False


def prepare():
    """Initialise hidapi on the main thread (macOS binds it to the caller's run loop)."""
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("logi.prepare() must run on the main thread")
    return _hid()


def _hid():
    """The ``hid`` module, set on macOS to open devices shared instead of seizing them."""
    global _shared_ready
    if sys.platform == "darwin" and not _shared_ready:
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("hidapi not initialised: call logi.prepare() on the main thread first")
    import hid

    if sys.platform == "darwin" and not _shared_ready:
        lib = ctypes.CDLL(hid.__file__)
        lib.hid_init()
        lib.hid_darwin_set_open_exclusive(0)
        _shared_ready = True
    return hid


def keyboard_product_ids(hid_module=None) -> list[int]:
    """Product ids of connected Logitech keyboards that also speak HID++."""
    hid_module = hid_module or _hid()
    infos = list(hid_module.enumerate(LOGITECH_VID))
    hidpp = {i.get("product_id") for i in infos if i.get("usage_page") == HIDPP_USAGE_PAGE}
    keyboards = {
        i.get("product_id") for i in infos if i.get("usage_page") == 0x01 and i.get("usage") == 0x06
    }
    return sorted(pid for pid in hidpp & keyboards if pid is not None)


def _open(hid_module, info, opener, open_timeout: float, sleep=time.sleep):
    deadline = time.monotonic() + open_timeout
    while True:
        try:
            if opener is not None:
                return opener(info)
            dev = hid_module.device()
            dev.open_path(info["path"])
            return dev
        except OSError:
            if time.monotonic() >= deadline:
                raise
            sleep(0.1)


DEVICE_ATTEMPTS = 3
REOPEN_PAUSE = 0.3
_LOOKUP_TIMEOUTS = frozenset({"no change-host feature (timeout)", "host info timeout"})


def _is_hidpp(info) -> bool:
    return info.get("usage_page") == HIDPP_USAGE_PAGE and info.get("usage") == HIDPP_LONG_USAGE


def _refind(hid_module, info):
    """The same HID++ collection from a fresh enumeration (its path can change), else *info*."""
    key = (info.get("product_id"), info.get("product_string"))
    for fresh in hid_module.enumerate(LOGITECH_VID):
        if _is_hidpp(fresh) and (fresh.get("product_id"), fresh.get("product_string")) == key:
            return fresh
    return info


def _switch_one(hid_module, info, channel, opener, open_timeout) -> str:
    dev = None
    try:
        dev = _open(hid_module, info, opener, open_timeout)
        return switch_device(dev, channel)
    except Exception as exc:
        return f"failed: {exc}"
    finally:
        if dev is not None:
            try:
                dev.close()
            except Exception:
                pass


def switch_all(
    channel: int,
    hid_module=None,
    opener: Callable | None = None,
    open_timeout: float = 0.0,
    sleep=time.sleep,
) -> dict[str, str]:
    """Send every Bluetooth HID++ Logitech device to *channel*. ``{product: result}``.

    *open_timeout* keeps retrying a device that will not open yet (Karabiner letting go).
    A device whose read-only lookups time out is closed, found again and reopened, up to
    ``DEVICE_ATTEMPTS`` times; the channel change itself is only ever sent once.
    """
    hid_module = hid_module or _hid()
    results: dict[str, str] = {}
    for info in hid_module.enumerate(LOGITECH_VID):
        if not _is_hidpp(info):
            continue
        name = info.get("product_string") or hex(info.get("product_id", 0))
        for attempt in range(1, DEVICE_ATTEMPTS + 1):
            if attempt > 1:
                sleep(REOPEN_PAUSE)
                info = _refind(hid_module, info)
            result = _switch_one(hid_module, info, channel, opener, open_timeout)
            if result not in _LOOKUP_TIMEOUTS:
                break
        results[name] = result if attempt == 1 else f"{result} (attempt {attempt})"
    return results


# ----- "this computer has the controls" ---------------------------------------

CONTROLS_MESSAGE = "This computer has the controls"
CONTROLS_SUBTITLE = "Keyboard and mouse are connected here"
NOTICE_SECONDS = 4.0

def hidpp_names(hid_module=None) -> frozenset[str]:
    """Names of the Logitech HID++ devices this computer lists right now.

    Measured on Windows (2026-12-10): a Bluetooth MX Keys that moves to another
    host drops out of ``hid.enumerate`` within a second and is listed again
    when it comes back, so being listed means it is connected here.
    """
    hid_module = hid_module or _hid()
    return frozenset(
        info.get("product_string") or hex(info.get("product_id", 0))
        for info in hid_module.enumerate(LOGITECH_VID)
        if _is_hidpp(info)
    )


class ArrivalWatch:
    """Pure: tells when a device that was away has come back to this computer.

    ``update(present, now)`` returns True once per arrival. A device must have
    been gone at least ``min_absent`` seconds first, so the flicker while one
    disconnects does not count, and arrivals within ``cooldown`` seconds of the
    last one (the mouse following the keyboard) are folded into it. The first
    reading only sets the baseline: starting up is not an arrival.
    """

    def __init__(self, min_absent: float = 3.0, cooldown: float = 10.0) -> None:
        self.min_absent = min_absent
        self.cooldown = cooldown
        self.present: frozenset[str] | None = None
        self.gone_since: dict[str, float] = {}
        self.last_fire = float("-inf")

    def update(self, present: frozenset[str], now: float) -> bool:
        if self.present is None:
            self.present = present
            return False
        for name in self.present - present:
            self.gone_since[name] = now
        arrived = [
            name for name in present - self.present
            if now - self.gone_since.pop(name, now) >= self.min_absent
        ]
        # A device that left and came back too fast is not away any more.
        for name in present:
            self.gone_since.pop(name, None)
        self.present = present
        if arrived and now - self.last_fire >= self.cooldown:
            self.last_fire = now
            return True
        return False


def watch_arrivals(
    on_arrival: Callable[[], None],
    should_stop: Callable[[], bool] = lambda: False,
    interval: float = 1.0,
    hid_module=None,
    clock=time.monotonic,
    sleep=time.sleep,
    watch: ArrivalWatch | None = None,
) -> None:
    """Poll the device list and call *on_arrival* when the controls come here.

    Runs until *should_stop()*; meant for a daemon thread. On macOS call
    ``prepare()`` on the main thread first.
    """
    watch = watch or ArrivalWatch()
    while not should_stop():
        try:
            if watch.update(hidpp_names(hid_module), clock()):
                on_arrival()
        except Exception:
            log.debug("arrival watch poll failed", exc_info=True)
        sleep(interval)
