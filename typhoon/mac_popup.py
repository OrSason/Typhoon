"""The "controls" popup on macOS, styled like the Windows one.

The card itself comes from ``popup_art.render`` (the same drawing as Windows),
rendered at the screen's backing scale so it is sharp on Retina. It is shown in
a borderless ``NSPanel`` with ``NSWindowStyleMaskNonactivatingPanel``: the panel
never becomes key or active, so the app you are typing in keeps focus. It sits
at the top centre of the main screen, just under the menu bar, ignores the
mouse, shows on every Space, and fades in and out on the run loop.

AppKit is main-thread only: call ``show`` through ``AppHelper.callAfter``.
"""

from __future__ import annotations

import io
import logging
import time

import AppKit
import Foundation
from PyObjCTools import AppHelper

from .popup_art import alpha_at, render

log = logging.getLogger("typhoon")

TOP_MARGIN = 12
TICK = 1 / 60
# Panels being shown; holding them keeps PyObjC from releasing them mid-fade.
_live: set = set()


def _ns_image(title: str, subtitle: str, scale: int):
    img = render(title, subtitle, scale=scale)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    raw = buf.getvalue()
    data = Foundation.NSData.dataWithBytes_length_(raw, len(raw))
    ns = AppKit.NSImage.alloc().initWithData_(data)
    w, h = img.width / scale, img.height / scale
    ns.setSize_((w, h))  # points, not pixels
    return ns, w, h


def show(title: str, seconds: float = 4.0, subtitle: str = "") -> None:
    """Show the popup for *seconds* (plus fades). Main thread only."""
    screen = AppKit.NSScreen.mainScreen() or AppKit.NSScreen.screens()[0]
    scale = max(1, int(round(screen.backingScaleFactor())))
    image, w, h = _ns_image(title, subtitle, scale)

    vf = screen.visibleFrame()  # excludes the menu bar and Dock; origin bottom-left
    x = vf.origin.x + (vf.size.width - w) / 2
    y = vf.origin.y + vf.size.height - h - TOP_MARGIN

    panel = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        ((x, y), (w, h)),
        AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel,
        AppKit.NSBackingStoreBuffered,
        False,
    )
    panel.setOpaque_(False)
    panel.setBackgroundColor_(AppKit.NSColor.clearColor())
    panel.setHasShadow_(False)  # the card image carries its own shadow
    panel.setLevel_(AppKit.NSStatusWindowLevel)
    panel.setIgnoresMouseEvents_(True)
    panel.setHidesOnDeactivate_(False)
    panel.setReleasedWhenClosed_(False)
    panel.setCollectionBehavior_(
        AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
        | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
        | AppKit.NSWindowCollectionBehaviorStationary
    )
    view = AppKit.NSImageView.alloc().initWithFrame_(((0, 0), (w, h)))
    view.setImage_(image)
    view.setImageScaling_(AppKit.NSImageScaleNone)
    panel.setContentView_(view)
    panel.setAlphaValue_(0.0)
    panel.orderFrontRegardless()  # shows it without activating Typhoon
    _live.add(panel)

    start = time.monotonic()

    def tick() -> None:
        alpha = alpha_at(time.monotonic() - start, seconds)
        if alpha is None:
            panel.orderOut_(None)
            _live.discard(panel)
            return
        panel.setAlphaValue_(alpha / 255)
        AppHelper.callLater(TICK, tick)

    tick()
