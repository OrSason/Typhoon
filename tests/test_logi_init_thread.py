"""hidapi is initialised on the main thread only (macOS binds it to that thread's run loop)."""

import os
import sys
import threading
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typhoon import logi  # noqa: E402


class FakeLib:
    def __init__(self):
        self.calls = []

    def hid_init(self):
        self.calls.append(("hid_init", threading.current_thread().name))

    def hid_darwin_set_open_exclusive(self, value):
        self.calls.append(("exclusive", value))


@pytest.fixture
def fake_hid(monkeypatch):
    lib = FakeLib()
    module = types.ModuleType("hid")
    module.__file__ = "/fake/hid.so"
    monkeypatch.setitem(sys.modules, "hid", module)
    monkeypatch.setattr(logi.ctypes, "CDLL", lambda _path: lib)
    monkeypatch.setattr(logi.sys, "platform", "darwin")
    monkeypatch.setattr(logi, "_shared_ready", False)
    return module, lib


def _in_worker(fn):
    out = {}

    def run():
        try:
            out["value"] = fn()
        except Exception as exc:
            out["error"] = exc

    t = threading.Thread(target=run, name="worker")
    t.start()
    t.join(2)
    return out


def test_worker_cannot_initialise_hidapi(fake_hid):
    _module, lib = fake_hid
    out = _in_worker(logi._hid)
    assert isinstance(out.get("error"), RuntimeError)
    assert lib.calls == []


def test_prepare_on_main_then_workers_reuse_it(fake_hid):
    module, lib = fake_hid
    assert logi.prepare() is module
    assert lib.calls == [("hid_init", "MainThread"), ("exclusive", 0)]
    for _ in range(3):
        assert _in_worker(logi._hid) == {"value": module}
    assert lib.calls == [("hid_init", "MainThread"), ("exclusive", 0)]


def test_prepare_refuses_worker_thread(fake_hid):
    _module, lib = fake_hid
    out = _in_worker(logi.prepare)
    assert isinstance(out.get("error"), RuntimeError)
    assert lib.calls == []


def test_other_platforms_need_no_main_thread(fake_hid, monkeypatch):
    module, lib = fake_hid
    monkeypatch.setattr(logi.sys, "platform", "win32")
    assert _in_worker(logi._hid) == {"value": module}
    assert lib.calls == []
