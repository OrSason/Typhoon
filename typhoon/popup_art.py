"""Draws the "controls" popup card. Pure Pillow, shared by Windows and macOS.

``render`` returns a straight-alpha RGBA image: a rounded dark card with a soft
shadow, a gradient badge with a keyboard icon, a title and an optional
subtitle. Each platform module only has to put it on screen
(``popup_win`` through ``UpdateLayeredWindow``, ``mac_popup`` through an
``NSPanel``). ``scale`` draws it for HiDPI screens: everything is multiplied, so
the Mac's Retina screens get a sharp card at the same size in points.
"""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CARD = (22, 26, 34, 246)
BORDER = (255, 255, 255, 26)
TITLE = (255, 255, 255, 255)
SUBTITLE = (160, 170, 186, 255)
ACCENT_TOP, ACCENT_BOTTOM = (59, 130, 246), (6, 182, 212)
RADIUS, SHADOW, PAD = 16, 14, 18
BADGE = 40
TITLE_PX, SUBTITLE_PX = 17, 13
FADE_IN, FADE_OUT = 0.15, 0.3
KEYBOARD_GLYPH = "\ue765"  # Segoe Fluent Icons / MDL2 "KeyboardClassic"

# (path, collection index, variation name). The first one that loads wins,
# so Windows and macOS each find their own system font.
TITLE_FONTS = (
    ("C:/Windows/Fonts/seguisb.ttf", 0, None),
    ("C:/Windows/Fonts/segoeuib.ttf", 0, None),
    ("C:/Windows/Fonts/segoeui.ttf", 0, None),
    ("/System/Library/Fonts/SFNS.ttf", 0, b"Semibold"),
    ("/System/Library/Fonts/HelveticaNeue.ttc", 1, None),
)
SUBTITLE_FONTS = (
    ("C:/Windows/Fonts/segoeui.ttf", 0, None),
    ("/System/Library/Fonts/SFNS.ttf", 0, b"Regular"),
    ("/System/Library/Fonts/HelveticaNeue.ttc", 0, None),
)
ICON_FONTS = (
    ("C:/Windows/Fonts/SegoeIcons.ttf", 0, None),
    ("C:/Windows/Fonts/segmdl2.ttf", 0, None),
)


def _font(candidates, size: int, fallback: bool = True):
    for path, index, variation in candidates:
        try:
            font = ImageFont.truetype(path, size, index=index)
        except OSError:
            continue
        if variation is not None:
            try:
                font.set_variation_by_name(variation)
            except Exception:
                pass
        return font
    return ImageFont.load_default(size) if fallback else None


def _draw_keyboard(d: ImageDraw.ImageDraw, size: int) -> None:
    """A simple keyboard outline, for systems without an icon font (macOS)."""
    w, h = size * 0.52, size * 0.34
    x0, y0 = (size - w) / 2, (size - h) / 2
    line = max(1, round(size / 20))
    d.rounded_rectangle((x0, y0, x0 + w, y0 + h), radius=size * 0.06, outline="white", width=line)
    key = size * 0.055
    cols, gap_x = 5, w / 6
    for row in range(2):
        y = y0 + h * (0.3 + 0.22 * row)
        for c in range(cols):
            x = x0 + gap_x * (c + 1)
            d.rectangle((x - key / 2, y - key / 2, x + key / 2, y + key / 2), fill="white")
    sy = y0 + h * 0.78
    d.line((x0 + w * 0.3, sy, x0 + w * 0.7, sy), fill="white", width=line)


def _badge(size: int) -> Image.Image:
    """A round badge with a top-to-bottom accent gradient and a keyboard icon."""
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
    d = ImageDraw.Draw(grad)
    icon = _font(ICON_FONTS, round(size * 0.5), fallback=False)
    if icon is not None:
        d.text((size / 2, size / 2), KEYBOARD_GLYPH, font=icon, fill=(255, 255, 255, 255), anchor="mm")
    else:
        _draw_keyboard(d, size)
    return grad


def render(title: str, subtitle: str = "", scale: int = 1) -> Image.Image:
    """The popup as a straight-alpha RGBA image, shadow margin included."""
    k = max(1, int(scale))
    radius, shadow_m, pad, badge = RADIUS * k, SHADOW * k, PAD * k, BADGE * k
    f_title = _font(TITLE_FONTS, TITLE_PX * k)
    f_sub = _font(SUBTITLE_FONTS, SUBTITLE_PX * k)
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    tw = probe.textlength(title, font=f_title)
    sw = probe.textlength(subtitle, font=f_sub) if subtitle else 0
    text_w = round(max(tw, sw))
    card_w = pad + badge + 14 * k + text_w + pad + 6 * k
    card_h = pad + badge + pad
    W, H = card_w + 2 * shadow_m, card_h + 2 * shadow_m

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (shadow_m, shadow_m + 4 * k, shadow_m + card_w, shadow_m + card_h + 4 * k),
        radius, fill=(0, 0, 0, 120),
    )
    img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(shadow_m / 2)))

    # Card drawn at 4x and scaled down, for smooth corners.
    s = 4
    big = Image.new("RGBA", (card_w * s, card_h * s), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle(
        (0, 0, card_w * s - 1, card_h * s - 1), radius * s, fill=CARD, outline=BORDER, width=s * k
    )
    card = big.resize((card_w, card_h), Image.LANCZOS)
    img.alpha_composite(card, (shadow_m, shadow_m))

    img.alpha_composite(_badge(badge), (shadow_m + pad, shadow_m + pad))
    d = ImageDraw.Draw(img)
    x = shadow_m + pad + badge + 14 * k
    mid = shadow_m + pad + badge / 2
    if subtitle:
        d.text((x, mid - 2 * k), title, font=f_title, fill=TITLE, anchor="ls")
        d.text((x, mid + 4 * k), subtitle, font=f_sub, fill=SUBTITLE, anchor="lt")
    else:
        d.text((x, mid), title, font=f_title, fill=TITLE, anchor="lm")
    return img


def alpha_at(elapsed: float, seconds: float) -> int | None:
    """Popup opacity 0-255 at *elapsed*: fade in, hold, fade out; None when done."""
    if elapsed < 0:
        return 0
    if elapsed < FADE_IN:
        return round(255 * elapsed / FADE_IN)
    if elapsed < seconds:
        return 255
    if elapsed < seconds + FADE_OUT:
        return round(255 * (1 - (elapsed - seconds) / FADE_OUT))
    return None
