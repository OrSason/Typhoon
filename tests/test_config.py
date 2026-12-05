"""Tests for where config.json lives and that it round-trips (no hardware needed)."""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typhoon import config  # noqa: E402

HOME = Path("/home/x")
SRC = Path("/src/Typhoon")


def test_windows_source_run_keeps_config_next_to_project():
    assert config.data_dir("win32", False, HOME, "/roaming", SRC) == SRC


def test_windows_exe_uses_appdata_not_the_unpack_folder():
    unpack = Path("/tmp/_MEI12345")
    got = config.data_dir("win32", True, HOME, "/roaming", unpack)
    assert got == Path("/roaming") / "Typhoon"
    assert unpack not in got.parents and got != unpack


def test_windows_exe_without_appdata_falls_back_to_home():
    got = config.data_dir("win32", True, HOME, None, SRC)
    assert got == HOME / "AppData" / "Roaming" / "Typhoon"
    assert config.data_dir("win32", True, HOME, "", SRC) == got


def test_mac_location_is_unchanged_frozen_or_not():
    want = HOME / "Library" / "Application Support" / "Typhoon"
    assert config.data_dir("darwin", False, HOME, None, SRC) == want
    assert config.data_dir("darwin", True, HOME, None, SRC) == want


def test_save_creates_the_folder_and_load_reads_it_back():
    saved = config.CONFIG_PATH
    with tempfile.TemporaryDirectory() as tmp:
        config.CONFIG_PATH = Path(tmp) / "Typhoon" / "config.json"
        try:
            cfg = config.load()
            assert cfg == config.DEFAULTS
            cfg["hotkey"] = "ctrl+alt+q"
            config.save(cfg)
            assert config.CONFIG_PATH.exists()
            assert config.load()["hotkey"] == "ctrl+alt+q"
        finally:
            config.CONFIG_PATH = saved


if __name__ == "__main__":
    import traceback

    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError:
                failures += 1
                print(f"FAIL {name}")
                traceback.print_exc()
    sys.exit(1 if failures else 0)
