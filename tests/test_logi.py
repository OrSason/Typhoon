"""Tests for the Logitech HID++ host switch, against a fake device (no hardware)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typhoon import logi  # noqa: E402

CH_INDEX = 0x0A


class FakeDevice:
    """Answers root getFeature(0x1814) and getHostInfo like an MX Master 3S."""

    def __init__(self, hosts=3, current=1, has_feature=True):
        self.hosts, self.current, self.has_feature = hosts, current, has_feature
        self.writes: list[bytes] = []
        self.pending: list[bytes] = []
        self.closed = False

    def write(self, data):
        data = bytes(data)
        self.writes.append(data)
        assert len(data) == logi.LONG_LEN and data[0] == logi.LONG_REPORT
        feat, fn_sw = data[2], data[3]
        if feat == logi.ROOT_INDEX:
            index = CH_INDEX if self.has_feature else 0
            self.pending.append(bytes([0x11, 0xFF, feat, fn_sw, index, 0, 1]).ljust(20, b"\0"))
        elif feat == CH_INDEX and fn_sw >> 4 == 0:
            self.pending.append(
                bytes([0x11, 0xFF, feat, fn_sw, self.hosts, self.current - 1]).ljust(20, b"\0")
            )
        elif feat == CH_INDEX and fn_sw >> 4 == 1:
            self.current = data[4] + 1

    def read(self, _size, _timeout_ms):
        return list(self.pending.pop(0)) if self.pending else []

    def close(self):
        self.closed = True


class FakeHid:
    def __init__(self, devices):
        self.devices = devices

    def enumerate(self, _vid):
        infos = [
            {"usage_page": 0xFF43, "usage": 0x0202, "product_string": name, "path": name}
            for name in self.devices
        ]
        infos.append({"usage_page": 1, "usage": 2, "product_string": "MX Master 3S", "path": "x"})
        return infos


def test_build_request_layout():
    msg = logi.build_request(0x0A, 1, b"\x02")
    assert msg[:5] == bytes([0x11, 0xFF, 0x0A, 0x1A, 0x02])
    assert len(msg) == 20 and msg[5:] == bytes(15)


def test_parse_response_ok_error_and_unrelated():
    req = logi.build_request(0x0A, 0)
    ok = bytes([0x11, 0xFF, 0x0A, 0x0A, 3, 0]).ljust(20, b"\0")
    assert logi.parse_response(req, ok) == ("ok", ok[4:])
    err = bytes([0x11, 0xFF, 0xFF, 0x0A, 0x0A, 0x05]).ljust(20, b"\0")
    assert logi.parse_response(req, err) == ("error", b"\x05")
    other = bytes([0x11, 0xFF, 0x04, 0x00, 1]).ljust(20, b"\0")
    assert logi.parse_response(req, other) is None


def test_switch_device_moves_to_channel():
    dev = FakeDevice(current=1)
    assert logi.switch_device(dev, 3) == "channel 1 -> 3"
    assert dev.current == 3
    assert dev.writes[-1][:5] == bytes([0x11, 0xFF, CH_INDEX, 0x1A, 2])


def test_switch_device_already_there_sends_nothing():
    dev = FakeDevice(current=3)
    assert logi.switch_device(dev, 3) == "already on channel 3"
    assert len(dev.writes) == 2


def test_switch_device_without_feature_or_channel():
    assert logi.switch_device(FakeDevice(has_feature=False), 3).startswith("no change-host")
    assert logi.switch_device(FakeDevice(hosts=2), 3) == "has only 2 channels"


def test_switch_all_only_touches_hidpp_collections():
    devices = {"MX KEYS B": FakeDevice(), "MX Master 3S": FakeDevice()}
    results = logi.switch_all(3, hid_module=FakeHid(devices), opener=lambda i: devices[i["path"]])
    assert results == {"MX KEYS B": "channel 1 -> 3", "MX Master 3S": "channel 1 -> 3"}
    assert all(d.closed for d in devices.values())


def test_switch_all_reports_open_failure():
    def boom(_info):
        raise OSError("open failed")

    results = logi.switch_all(3, hid_module=FakeHid({"MX KEYS B": None}), opener=boom)
    assert results == {"MX KEYS B": "failed: open failed"}


def test_valid_channel():
    assert logi.valid_channel(3) == 3
    assert logi.valid_channel("1") == 1
    for bad in (0, 4, "", None, "x"):
        assert logi.valid_channel(bad) is None


def test_keyboard_product_ids_needs_keyboard_and_hidpp():
    class Enum:
        def enumerate(self, _vid):
            return [
                {"product_id": 0xB380, "usage_page": 0x01, "usage": 0x06},
                {"product_id": 0xB380, "usage_page": 0xFF43, "usage": 0x0202},
                {"product_id": 0xB034, "usage_page": 0x01, "usage": 0x02},
                {"product_id": 0xB034, "usage_page": 0xFF43, "usage": 0x0202},
                {"product_id": 0xC52B, "usage_page": 0x01, "usage": 0x06},
            ]

    assert logi.keyboard_product_ids(Enum()) == [0xB380]


def test_open_retries_until_device_frees_up():
    calls = {"n": 0}
    dev = FakeDevice()

    def opener(_info):
        calls["n"] += 1
        if calls["n"] < 3:
            raise OSError("open failed")
        return dev

    assert logi._open(None, {}, opener, 5.0, sleep=lambda _s: None) is dev
    assert calls["n"] == 3


class DropsFirstDevice(FakeDevice):
    """A Bluetooth device that misses the first *drops* requests."""

    def __init__(self, drops, **kw):
        super().__init__(**kw)
        self.drops = drops

    def write(self, data):
        if self.drops:
            self.drops -= 1
            self.writes.append(bytes(data))
            return
        super().write(data)


def test_missed_request_is_sent_again(monkeypatch):
    monkeypatch.setattr(logi, "CALL_TIMEOUT", 0.01)
    dev = DropsFirstDevice(1, current=1)
    assert logi.switch_device(dev, 3) == "channel 1 -> 3"
    assert dev.current == 3


def test_device_that_never_answers_times_out(monkeypatch):
    monkeypatch.setattr(logi, "CALL_TIMEOUT", 0.01)
    dev = DropsFirstDevice(99, current=1)
    assert logi.switch_device(dev, 3) == "no change-host feature (timeout)"
    assert len(dev.writes) == logi.CALL_ATTEMPTS


def _change_writes(dev):
    return [w for w in dev.writes if w[2] == CH_INDEX and w[3] >> 4 == 1]


class CountingOpener:
    def __init__(self, dev):
        self.dev, self.opens = dev, 0

    def __call__(self, _info):
        self.opens += 1
        return self.dev


def test_device_that_misses_a_whole_open_is_reopened(monkeypatch):
    monkeypatch.setattr(logi, "CALL_TIMEOUT", 0.01)
    dev = DropsFirstDevice(logi.CALL_ATTEMPTS, current=1)
    opener = CountingOpener(dev)
    results = logi.switch_all(3, hid_module=FakeHid({"MX KEYS B": dev}), opener=opener, sleep=lambda _s: None)
    assert results == {"MX KEYS B": "channel 1 -> 3 (attempt 2)"}
    assert opener.opens == 2
    assert len(_change_writes(dev)) == 1


def test_host_info_timeout_is_also_reopened(monkeypatch):
    monkeypatch.setattr(logi, "CALL_TIMEOUT", 0.01)

    class DropsHostInfo(FakeDevice):
        def __init__(self):
            super().__init__(current=1)
            self.drops = logi.CALL_ATTEMPTS

        def write(self, data):
            data = bytes(data)
            if self.drops and data[2] == CH_INDEX and data[3] >> 4 == 0:
                self.drops -= 1
                self.writes.append(data)
                return
            super().write(data)

    dev = DropsHostInfo()
    results = logi.switch_all(3, hid_module=FakeHid({"MX KEYS B": dev}), opener=CountingOpener(dev), sleep=lambda _s: None)
    assert results == {"MX KEYS B": "channel 1 -> 3 (attempt 2)"}
    assert len(_change_writes(dev)) == 1


def test_device_that_never_answers_gives_up_after_all_attempts(monkeypatch):
    monkeypatch.setattr(logi, "CALL_TIMEOUT", 0.01)
    dev = DropsFirstDevice(99, current=1)
    opener = CountingOpener(dev)
    pauses = []
    results = logi.switch_all(3, hid_module=FakeHid({"MX KEYS B": dev}), opener=opener, sleep=pauses.append)
    assert results == {"MX KEYS B": f"no change-host feature (timeout) (attempt {logi.DEVICE_ATTEMPTS})"}
    assert opener.opens == logi.DEVICE_ATTEMPTS
    assert pauses == [logi.REOPEN_PAUSE] * (logi.DEVICE_ATTEMPTS - 1)
    assert _change_writes(dev) == []


def test_answering_device_is_opened_once():
    devices = {"MX KEYS B": FakeDevice(current=3), "MX Master 3S": FakeDevice()}
    openers = {name: CountingOpener(dev) for name, dev in devices.items()}
    results = logi.switch_all(3, hid_module=FakeHid(devices), opener=lambda i: openers[i["path"]](i))
    assert results == {"MX KEYS B": "already on channel 3", "MX Master 3S": "channel 1 -> 3"}
    assert [o.opens for o in openers.values()] == [1, 1]


def test_open_failure_is_not_retried():
    calls = {"n": 0}

    def boom(_info):
        calls["n"] += 1
        raise OSError("open failed")

    results = logi.switch_all(3, hid_module=FakeHid({"MX KEYS B": None}), opener=boom, sleep=lambda _s: None)
    assert results == {"MX KEYS B": "failed: open failed"}
    assert calls["n"] == 1


def test_refind_picks_up_a_new_path():
    class Moves:
        def enumerate(self, _vid):
            return [
                {"usage_page": 1, "usage": 6, "product_id": 0xB380, "product_string": "MX KEYS B", "path": b"kbd"},
                {"usage_page": 0xFF43, "usage": 0x0202, "product_id": 0xB380, "product_string": "MX KEYS B", "path": b"new"},
            ]

    old = {"usage_page": 0xFF43, "usage": 0x0202, "product_id": 0xB380, "product_string": "MX KEYS B", "path": b"old"}
    assert logi._refind(Moves(), old)["path"] == b"new"
    gone = dict(old, product_id=0xB034, product_string="MX Master 3S")
    assert logi._refind(Moves(), gone) is gone
