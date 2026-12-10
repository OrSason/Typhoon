"""mac_popup against fake AppKit classes: runs anywhere, checks the contract.

The real panel can only be seen on a Mac; this pins what must hold there:
a non-activating, click-through panel at the top centre that fades and leaves.
"""

import importlib
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Rect:
    def __init__(self, x, y, w, h):
        self.origin = types.SimpleNamespace(x=x, y=y)
        self.size = types.SimpleNamespace(width=w, height=h)


class FakeScreen:
    def backingScaleFactor(self):
        return 2.0

    def visibleFrame(self):
        return Rect(0, 0, 1728, 1080)  # menu bar already excluded


class FakePanel:
    made = []

    def __init__(self):
        self.calls = {}
        FakePanel.made.append(self)

    @classmethod
    def alloc(cls):
        return cls()

    def initWithContentRect_styleMask_backing_defer_(self, rect, mask, backing, defer):
        self.rect, self.mask = rect, mask
        return self

    def __getattr__(self, name):
        def record(*args):
            self.calls.setdefault(name, []).append(args)
        return record


class FakeObj:
    @classmethod
    def alloc(cls):
        return cls()

    def __getattr__(self, name):
        return lambda *a, **k: self


@pytest.fixture
def mac_popup(monkeypatch):
    appkit = types.SimpleNamespace(
        NSScreen=types.SimpleNamespace(mainScreen=lambda: FakeScreen(), screens=lambda: [FakeScreen()]),
        NSPanel=FakePanel, NSImage=FakeObj, NSImageView=FakeObj,
        NSColor=types.SimpleNamespace(clearColor=lambda: "clear"),
        NSWindowStyleMaskBorderless=0, NSWindowStyleMaskNonactivatingPanel=1 << 7,
        NSBackingStoreBuffered=2, NSStatusWindowLevel=25,
        NSWindowCollectionBehaviorCanJoinAllSpaces=1, NSWindowCollectionBehaviorFullScreenAuxiliary=256,
        NSWindowCollectionBehaviorStationary=16, NSImageScaleNone=2,
    )
    foundation = types.SimpleNamespace(NSData=types.SimpleNamespace(dataWithBytes_length_=lambda b, n: b))
    clock = {"now": 0.0}
    helper = types.SimpleNamespace()
    pending = []
    helper.callLater = lambda delay, fn: pending.append((delay, fn))
    tools = types.ModuleType("PyObjCTools")
    tools.AppHelper = helper
    monkeypatch.setitem(sys.modules, "AppKit", appkit)
    monkeypatch.setitem(sys.modules, "Foundation", foundation)
    monkeypatch.setitem(sys.modules, "PyObjCTools", tools)
    monkeypatch.setitem(sys.modules, "PyObjCTools.AppHelper", helper)
    # A fresh import each time, bound to this test's fakes. ``from typhoon
    # import mac_popup`` would hand back the package attribute left by the
    # previous test, still wired to that test's fake AppHelper.
    sys.modules.pop("typhoon.mac_popup", None)
    mod = importlib.import_module("typhoon.mac_popup")

    monkeypatch.setattr(mod.time, "monotonic", lambda: clock["now"])
    FakePanel.made.clear()
    mod._clock, mod._pending = clock, pending
    yield mod
    sys.modules.pop("typhoon.mac_popup", None)


def run_until_done(mod, limit=2000):
    for _ in range(limit):
        if not mod._pending:
            return
        delay, fn = mod._pending.pop(0)
        mod._clock["now"] += delay
        fn()
    raise AssertionError("popup never finished")


def test_panel_never_activates_and_ignores_the_mouse(mac_popup):
    mac_popup.show("This computer has the controls", 4, "Keyboard and mouse are connected here")
    panel = FakePanel.made[-1]
    assert panel.mask & (1 << 7)  # NSWindowStyleMaskNonactivatingPanel
    assert panel.calls["setIgnoresMouseEvents_"] == [(True,)]
    assert "orderFrontRegardless" in panel.calls
    assert "makeKeyAndOrderFront_" not in panel.calls
    assert "makeKeyWindow" not in panel.calls


def test_panel_sits_at_top_centre(mac_popup):
    mac_popup.show("This computer has the controls", 4, "Keyboard and mouse are connected here")
    (x, y), (w, h) = FakePanel.made[-1].rect
    assert abs((x + w / 2) - 1728 / 2) < 1
    assert y + h == 1080 - mac_popup.TOP_MARGIN


def test_panel_fades_out_and_is_released(mac_popup):
    mac_popup.show("This computer has the controls", 1, "x")
    panel = FakePanel.made[-1]
    assert panel in mac_popup._live
    run_until_done(mac_popup)
    alphas = [a[0] for a in panel.calls["setAlphaValue_"]]
    assert alphas[0] == 0.0 and max(alphas) == 1.0
    assert "orderOut_" in panel.calls
    assert panel not in mac_popup._live
