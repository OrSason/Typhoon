"""A small popup for Windows at the top centre of the screen.

Typhoon's tray balloons (``pystray.Icon.notify``) went unseen on Windows 11:
the "controls arrived" notice was logged but never appeared. This draws its own
window instead, so it does not depend on the notification settings.

It must never take keyboard focus: you are typing into another app when the
keyboard arrives. A Tk window was tried first and took focus when mapped, so
this is a plain Win32 window created ``WS_EX_NOACTIVATE`` and shown with
``SW_SHOWNOACTIVATE``.

The card is drawn with Pillow (``render``: rounded corners, soft shadow, badge,
title and subtitle) and shown with ``UpdateLayeredWindow`` and per-pixel alpha,
so the corners and shadow blend into whatever is behind it. It fades in, holds
and fades out. Each popup runs its own message loop on its own thread.
"""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import wintypes

from PIL import Image, ImageDraw, ImageFilter, ImageFont

log = logging.getLogger("typhoon")

# ----- look ------------------------------------------------------------------

FONTS = "C:/Windows/Fonts/"
CARD = (22, 26, 34, 246)
BORDER = (255, 255, 255, 26)
TITLE = (255, 255, 255, 255)
SUBTITLE = (160, 170, 186, 255)
ACCENT_TOP, ACCENT_BOTTOM = (59, 130, 246), (6, 182, 212)
RADIUS, SHADOW, PAD = 16, 14, 18
BADGE = 40
KEYBOARD_GLYPH = "\ue765"  # Segoe Fluent Icons / MDL2 "KeyboardClassic"


def _font(names: tuple[str, ...], size: int):
    for name in names:
        try:
            return ImageFont.truetype(FONTS + name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _badge(size: int) -> Image.Image:
    """A round badge with a top-to-bottom accent gradient and a keyboard glyph."""
    grad = Image.new("RGBA", (size, size))
    px = grad.load()
    for y in range(size):
        t = y / (size - 1)
        c = tuple(round(a + (b - a) * t) for a, b in zip(ACCENT_TOP, ACCENT_BOTTOM))
        for x in range(size):
            px[x, y] = (*c, 255)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    grad.putalpha(mask.resize((size, size), Image.LANCZOS))
    icon = _font(("SegoeIcons.ttf", "segmdl2.ttf"), round(size * 0.5))
    d = ImageDraw.Draw(grad)
    d.text((size / 2, size / 2), KEYBOARD_GLYPH, font=icon, fill=(255, 255, 255, 255), anchor="mm")
    return grad


def render(title: str, subtitle: str = "") -> Image.Image:
    """The popup as a straight-alpha RGBA image, shadow margin included."""
    f_title = _font(("seguisb.ttf", "segoeuib.ttf", "segoeui.ttf"), 17)
    f_sub = _font(("segoeui.ttf",), 13)
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    tw = probe.textlength(title, font=f_title)
    sw = probe.textlength(subtitle, font=f_sub) if subtitle else 0
    text_w = round(max(tw, sw))
    card_w = PAD + BADGE + 14 + text_w + PAD + 6
    card_h = PAD + BADGE + PAD
    W, H = card_w + 2 * SHADOW, card_h + 2 * SHADOW

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (SHADOW, SHADOW + 4, SHADOW + card_w, SHADOW + card_h + 4), RADIUS, fill=(0, 0, 0, 120)
    )
    img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(SHADOW / 2)))

    # Card drawn at 4x and scaled down, for smooth corners.
    s = 4
    big = Image.new("RGBA", (card_w * s, card_h * s), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle(
        (0, 0, card_w * s - 1, card_h * s - 1), RADIUS * s, fill=CARD, outline=BORDER, width=s
    )
    card = big.resize((card_w, card_h), Image.LANCZOS)
    img.alpha_composite(card, (SHADOW, SHADOW))

    img.alpha_composite(_badge(BADGE), (SHADOW + PAD, SHADOW + PAD))
    d = ImageDraw.Draw(img)
    x = SHADOW + PAD + BADGE + 14
    mid = SHADOW + PAD + BADGE / 2
    if subtitle:
        d.text((x, mid - 2), title, font=f_title, fill=TITLE, anchor="ls")
        d.text((x, mid + 4), subtitle, font=f_sub, fill=SUBTITLE, anchor="lt")
    else:
        d.text((x, mid), title, font=f_title, fill=TITLE, anchor="lm")
    return img


# ----- Win32 -----------------------------------------------------------------

WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
SW_SHOWNOACTIVATE = 4
WM_DESTROY, WM_TIMER = 0x0002, 0x0113
ULW_ALPHA = 0x2
SPI_GETWORKAREA = 0x0030
CLASS_NAME = "TyphoonPopup"
FADE_IN, FADE_OUT, TICK_MS = 0.15, 0.3, 15
TOP_MARGIN = 16

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


_user32 = _gdi32 = None
_class_lock = threading.Lock()
_class_ready = False
# hwnd -> per-popup state the window procedure needs.
_popups: dict[int, dict] = {}


def _api():
    global _user32, _gdi32
    if _user32 is None:
        u, g = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32")
        H, P = wintypes.HANDLE, ctypes.c_void_p
        u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.DefWindowProcW.restype = LRESULT
        u.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        u.CreateWindowExW.restype = wintypes.HWND
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, P]
        u.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
        u.DestroyWindow.argtypes = [wintypes.HWND]
        u.GetDC.argtypes = [wintypes.HWND]
        u.GetDC.restype = wintypes.HDC
        u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        u.UpdateLayeredWindow.argtypes = [
            wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE),
            wintypes.HDC, ctypes.POINTER(wintypes.POINT), wintypes.DWORD,
            ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD,
        ]
        u.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, P, wintypes.UINT]
        u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        u.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        u.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        g.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g.CreateCompatibleDC.restype = wintypes.HDC
        g.CreateDIBSection.argtypes = [wintypes.HDC, P, wintypes.UINT, ctypes.POINTER(P), H, wintypes.DWORD]
        g.CreateDIBSection.restype = wintypes.HBITMAP
        g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g.SelectObject.restype = wintypes.HGDIOBJ
        g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        g.DeleteDC.argtypes = [wintypes.HDC]
        _user32, _gdi32 = u, g
    return _user32, _gdi32


def _alpha_at(elapsed: float, seconds: float) -> int | None:
    """Window opacity 0-255 at *elapsed*, or None when the popup is done. Pure."""
    if elapsed < 0:
        return 0
    if elapsed < FADE_IN:
        return round(255 * elapsed / FADE_IN)
    if elapsed < seconds:
        return 255
    if elapsed < seconds + FADE_OUT:
        return round(255 * (1 - (elapsed - seconds) / FADE_OUT))
    return None


def _apply(hwnd, alpha: int) -> None:
    u, _ = _api()
    st = _popups[hwnd]
    blend = BLENDFUNCTION(0, 0, alpha, 1)  # AC_SRC_OVER, AC_SRC_ALPHA
    u.UpdateLayeredWindow(
        hwnd, None, ctypes.byref(st["pos"]), ctypes.byref(st["size"]),
        st["hdc"], ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(blend), ULW_ALPHA,
    )


@WNDPROC
def _wndproc(hwnd, msg, wparam, lparam):
    u, g = _api()
    if msg == WM_TIMER and hwnd in _popups:
        st = _popups[hwnd]
        alpha = _alpha_at(time.monotonic() - st["start"], st["seconds"])
        if alpha is None:
            u.KillTimer(hwnd, 1)
            u.DestroyWindow(hwnd)
        else:
            _apply(hwnd, alpha)
        return 0
    if msg == WM_DESTROY:
        st = _popups.pop(hwnd, None)
        if st:
            g.SelectObject(st["hdc"], st["old"])
            g.DeleteObject(st["bmp"])
            g.DeleteDC(st["hdc"])
        u.PostQuitMessage(0)
        return 0
    return u.DefWindowProcW(hwnd, msg, wparam, lparam)


def _register() -> None:
    global _class_ready
    with _class_lock:
        if _class_ready:
            return
        u, _ = _api()
        wc = WNDCLASSW()
        wc.lpfnWndProc = _wndproc
        wc.lpszClassName = CLASS_NAME
        wc.hInstance = ctypes.windll.kernel32.GetModuleHandleW(None)
        if not u.RegisterClassW(ctypes.byref(wc)):
            raise OSError(ctypes.get_last_error(), "RegisterClassW failed")
        _class_ready = True


def _bitmap(img: Image.Image):
    """A memory DC holding *img* as a premultiplied 32-bit top-down DIB."""
    _, g = _api()
    w, h = img.size
    bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    hdc = g.CreateCompatibleDC(None)
    bmp = g.CreateDIBSection(hdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    if not bmp:
        g.DeleteDC(hdc)
        raise OSError("CreateDIBSection failed")
    data = img.convert("RGBa").tobytes("raw", "BGRa")
    ctypes.memmove(bits, data, len(data))
    old = g.SelectObject(hdc, bmp)
    return hdc, bmp, old


def _show(title: str, subtitle: str, seconds: float) -> None:
    u, _ = _api()
    _register()
    img = render(title, subtitle)
    w, h = img.size
    work = wintypes.RECT()
    u.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(work), 0)
    # Top centre of the primary screen's work area.
    x, y = (work.left + work.right - w) // 2, work.top + TOP_MARGIN
    hwnd = u.CreateWindowExW(
        WS_EX_NOACTIVATE | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_TRANSPARENT,
        CLASS_NAME, "Typhoon", WS_POPUP, x, y, w, h, None, None,
        ctypes.windll.kernel32.GetModuleHandleW(None), None,
    )
    if not hwnd:
        raise OSError(ctypes.get_last_error(), "CreateWindowExW failed")
    hdc, bmp, old = _bitmap(img)
    _popups[hwnd] = {
        "hdc": hdc, "bmp": bmp, "old": old, "pos": wintypes.POINT(x, y),
        "size": wintypes.SIZE(w, h), "start": time.monotonic(), "seconds": seconds,
    }
    _apply(hwnd, 0)
    u.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    u.SetTimer(hwnd, 1, TICK_MS, None)
    msg = wintypes.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        u.TranslateMessage(ctypes.byref(msg))
        u.DispatchMessageW(ctypes.byref(msg))


def show(title: str, seconds: float = 4.0, subtitle: str = "") -> None:
    """Show a popup at the top centre for *seconds* (plus fades), without taking focus."""

    def run() -> None:
        try:
            _show(title, subtitle, seconds)
        except Exception:
            log.exception("popup failed")

    threading.Thread(target=run, daemon=True).start()
