"""Tests for the brief Karabiner-Elements release (temp files only, never the real config)."""

import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typhoon import karabiner  # noqa: E402

VID, PID = 0x046D, 0xB380
COMPACT = '{\n    "profiles": [{ "name": "Default", "selected": true, "complex_modifications": { "rules": [] } }]\n}\n'


def _profile(cfg):
    return cfg["profiles"][0]


def test_ignore_then_restore_adds_and_removes_entry():
    cfg = json.loads(COMPACT)
    original = copy.deepcopy(cfg)
    undo = karabiner.ignore_devices(cfg, VID, [PID])
    assert _profile(cfg)["devices"] == [
        {"identifiers": {"is_keyboard": True, "product_id": PID, "vendor_id": VID}, "ignore": True}
    ]
    karabiner.restore_devices(cfg, undo)
    assert cfg == original


def test_existing_entry_keeps_its_other_settings():
    cfg = json.loads(COMPACT)
    entry = {
        "identifiers": {"is_keyboard": True, "product_id": PID, "vendor_id": VID},
        "simple_modifications": [{"from": {"key_code": "a"}, "to": [{"key_code": "b"}]}],
    }
    _profile(cfg)["devices"] = [entry]
    original = copy.deepcopy(cfg)
    undo = karabiner.ignore_devices(cfg, VID, [PID])
    assert entry["ignore"] is True and undo[0]["created"] is False
    karabiner.restore_devices(cfg, undo)
    assert cfg == original


def test_existing_ignore_false_goes_back_to_false():
    cfg = json.loads(COMPACT)
    _profile(cfg)["devices"] = [
        {"identifiers": {"is_keyboard": True, "product_id": PID, "vendor_id": VID}, "ignore": False}
    ]
    undo = karabiner.ignore_devices(cfg, VID, [PID])
    karabiner.restore_devices(cfg, undo)
    assert _profile(cfg)["devices"][0]["ignore"] is False


def test_already_ignored_needs_nothing():
    cfg = json.loads(COMPACT)
    _profile(cfg)["devices"] = [
        {"identifiers": {"is_keyboard": True, "product_id": PID, "vendor_id": VID}, "ignore": True}
    ]
    assert karabiner.ignore_devices(cfg, VID, [PID]) == []


def test_pointing_device_entry_is_not_touched():
    cfg = json.loads(COMPACT)
    mouse = {"identifiers": {"is_pointing_device": True, "product_id": PID, "vendor_id": VID}}
    _profile(cfg)["devices"] = [mouse]
    karabiner.ignore_devices(cfg, VID, [PID])
    assert "ignore" not in mouse and len(_profile(cfg)["devices"]) == 2


def test_released_restores_exact_bytes(tmp_path):
    path, marker = tmp_path / "karabiner.json", tmp_path / "marker.json"
    path.write_text(COMPACT)
    with karabiner.released(VID, [PID], marker, path) as did:
        assert did and marker.exists()
        assert _profile(json.loads(path.read_text()))["devices"][0]["ignore"] is True
    assert path.read_text() == COMPACT
    assert not marker.exists()


def test_released_restores_even_when_block_raises(tmp_path):
    path, marker = tmp_path / "karabiner.json", tmp_path / "marker.json"
    path.write_text(COMPACT)
    try:
        with karabiner.released(VID, [PID], marker, path):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert path.read_text() == COMPACT and not marker.exists()


def test_released_structural_undo_when_file_changed_meanwhile(tmp_path):
    path, marker = tmp_path / "karabiner.json", tmp_path / "marker.json"
    path.write_text(COMPACT)
    with karabiner.released(VID, [PID], marker, path):
        cfg = json.loads(path.read_text())
        _profile(cfg)["name"] = "Renamed"
        path.write_text(json.dumps(cfg))
    cfg = json.loads(path.read_text())
    assert _profile(cfg)["name"] == "Renamed" and "devices" not in _profile(cfg)


def test_released_is_a_no_op_without_config_or_keyboards(tmp_path):
    marker = tmp_path / "marker.json"
    with karabiner.released(VID, [PID], marker, tmp_path / "missing.json") as did:
        assert did is False
    path = tmp_path / "karabiner.json"
    path.write_text(COMPACT)
    with karabiner.released(VID, [], marker, path) as did:
        assert did is False
    assert path.read_text() == COMPACT


def test_recover_after_crash(tmp_path):
    path, marker = tmp_path / "karabiner.json", tmp_path / "marker.json"
    path.write_text(COMPACT)
    ctx = karabiner.released(VID, [PID], marker, path)
    ctx.__enter__()
    assert path.read_text() != COMPACT
    assert karabiner.recover(marker, path) is True
    assert path.read_text() == COMPACT and not marker.exists()
    assert karabiner.recover(marker, path) is False
