"""Switch the macOS input source (keyboard layout) by language.

Uses the Carbon Text Input Sources API through ctypes. Call :func:`switch`
on the main thread.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging

log = logging.getLogger(__name__)

_vp = ctypes.c_void_p
_UTF8 = 0x08000100

_carbon = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Carbon"))
_cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))

_cf.CFArrayGetCount.restype = ctypes.c_long
_cf.CFArrayGetCount.argtypes = [_vp]
_cf.CFArrayGetValueAtIndex.restype = _vp
_cf.CFArrayGetValueAtIndex.argtypes = [_vp, ctypes.c_long]
_cf.CFStringGetCString.restype = ctypes.c_bool
_cf.CFStringGetCString.argtypes = [_vp, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
_cf.CFEqual.restype = ctypes.c_bool
_cf.CFEqual.argtypes = [_vp, _vp]
_cf.CFRelease.argtypes = [_vp]
_carbon.TISCreateInputSourceList.restype = _vp
_carbon.TISCreateInputSourceList.argtypes = [_vp, ctypes.c_bool]
_carbon.TISCopyCurrentKeyboardInputSource.restype = _vp
_carbon.TISGetInputSourceProperty.restype = _vp
_carbon.TISGetInputSourceProperty.argtypes = [_vp, _vp]
_carbon.TISSelectInputSource.restype = ctypes.c_int32
_carbon.TISSelectInputSource.argtypes = [_vp]


def _const(lib, name: str):
    return _vp.in_dll(lib, name).value


_P_ID = _const(_carbon, "kTISPropertyInputSourceID")
_P_CATEGORY = _const(_carbon, "kTISPropertyInputSourceCategory")
_P_SELECTABLE = _const(_carbon, "kTISPropertyInputSourceIsSelectCapable")
_P_LANGS = _const(_carbon, "kTISPropertyInputSourceLanguages")
_CAT_KEYBOARD = _const(_carbon, "kTISCategoryKeyboardInputSource")
_TRUE = _const(_cf, "kCFBooleanTrue")


def _str(cfstr) -> str:
    if not cfstr:
        return ""
    buf = ctypes.create_string_buffer(256)
    return buf.value.decode() if _cf.CFStringGetCString(cfstr, buf, 256, _UTF8) else ""


def _primary_lang(src) -> str:
    langs = _carbon.TISGetInputSourceProperty(src, _P_LANGS)
    if not langs or not _cf.CFArrayGetCount(langs):
        return ""
    return _str(_cf.CFArrayGetValueAtIndex(langs, 0))


def current_id() -> str:
    src = _carbon.TISCopyCurrentKeyboardInputSource()
    try:
        return _str(_carbon.TISGetInputSourceProperty(src, _P_ID))
    finally:
        _cf.CFRelease(src)


def enabled_sources() -> list[tuple[str, str]]:
    """``[(source_id, primary_language)]`` for selectable keyboard sources."""
    out: list[tuple[str, str]] = []
    arr = _carbon.TISCreateInputSourceList(None, False)
    try:
        for i in range(_cf.CFArrayGetCount(arr)):
            src = _cf.CFArrayGetValueAtIndex(arr, i)
            cat = _carbon.TISGetInputSourceProperty(src, _P_CATEGORY)
            sel = _carbon.TISGetInputSourceProperty(src, _P_SELECTABLE)
            if cat and _cf.CFEqual(cat, _CAT_KEYBOARD) and sel == _TRUE:
                out.append((_str(_carbon.TISGetInputSourceProperty(src, _P_ID)), _primary_lang(src)))
    finally:
        _cf.CFRelease(arr)
    return out


def switch(lang: str) -> bool:
    """Select the first enabled keyboard source whose primary language is *lang*."""
    try:
        arr = _carbon.TISCreateInputSourceList(None, False)
        try:
            for i in range(_cf.CFArrayGetCount(arr)):
                src = _cf.CFArrayGetValueAtIndex(arr, i)
                cat = _carbon.TISGetInputSourceProperty(src, _P_CATEGORY)
                sel = _carbon.TISGetInputSourceProperty(src, _P_SELECTABLE)
                if not (cat and _cf.CFEqual(cat, _CAT_KEYBOARD) and sel == _TRUE):
                    continue
                if _primary_lang(src).split("-")[0] == lang:
                    return _carbon.TISSelectInputSource(src) == 0
        finally:
            _cf.CFRelease(arr)
    except Exception:
        log.exception("input source switch failed")
    return False
