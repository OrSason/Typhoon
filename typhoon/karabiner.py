"""Briefly stop Karabiner-Elements from grabbing a keyboard.

Karabiner opens every keyboard it remaps exclusively, so nothing else can send
it HID++ commands. Marking the device ``ignore`` in the selected profile makes
Karabiner let go; ``restore`` puts the profile back exactly as it was.
"""

from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path

CONFIG_PATH = Path.home() / ".config" / "karabiner" / "karabiner.json"


def _selected_profile(cfg: dict) -> dict | None:
    profiles = cfg.get("profiles") or []
    for profile in profiles:
        if profile.get("selected"):
            return profile
    return profiles[0] if profiles else None


def _matches(entry: dict, vendor_id: int, product_id: int) -> bool:
    ids = entry.get("identifiers") or {}
    return (
        ids.get("vendor_id") == vendor_id
        and ids.get("product_id") == product_id
        and ids.get("is_keyboard", False)
        and not ids.get("is_pointing_device", False)
    )


def ignore_devices(cfg: dict, vendor_id: int, product_ids: list[int]) -> list[dict]:
    """Mark each keyboard ignored in *cfg*; returns what ``restore_devices`` needs."""
    profile = _selected_profile(cfg)
    if profile is None:
        return []
    devices = profile.setdefault("devices", [])
    undo: list[dict] = []
    for product_id in product_ids:
        entry = next((d for d in devices if _matches(d, vendor_id, product_id)), None)
        if entry is None:
            devices.append(
                {
                    "identifiers": {
                        "is_keyboard": True,
                        "product_id": product_id,
                        "vendor_id": vendor_id,
                    },
                    "ignore": True,
                }
            )
            undo.append({"vendor_id": vendor_id, "product_id": product_id, "created": True})
        elif not entry.get("ignore", False):
            had_key = "ignore" in entry
            entry["ignore"] = True
            undo.append(
                {"vendor_id": vendor_id, "product_id": product_id, "created": False, "had_key": had_key}
            )
    return undo


def restore_devices(cfg: dict, undo: list[dict]) -> None:
    profile = _selected_profile(cfg)
    if profile is None:
        return
    devices = profile.get("devices") or []
    for item in undo:
        entry = next(
            (d for d in devices if _matches(d, item["vendor_id"], item["product_id"])), None
        )
        if entry is None:
            continue
        if item["created"]:
            devices.remove(entry)
        elif item.get("had_key"):
            entry["ignore"] = False
        else:
            entry.pop("ignore", None)
    if not devices and "devices" in profile:
        del profile["devices"]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".typhoon-tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _put_back(path: Path, state: dict) -> None:
    """Original bytes if nobody else wrote the file meanwhile, else a structural undo."""
    current = path.read_text(encoding="utf-8")
    if _sha(current) == state["ours_sha"]:
        _write_text(path, state["original"])
        return
    cfg = json.loads(current)
    restore_devices(cfg, state["undo"])
    _write_text(path, json.dumps(cfg, indent=4, ensure_ascii=False) + "\n")


def recover(marker: Path, path: Path = CONFIG_PATH) -> bool:
    """Undo a release a crashed run left behind. True if something was restored."""
    try:
        state = json.loads(marker.read_text(encoding="utf-8"))
        state["undo"], state["original"], state["ours_sha"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if path.exists():
        _put_back(path, state)
    marker.unlink(missing_ok=True)
    return True


@contextmanager
def released(vendor_id: int, product_ids: list[int], marker: Path, path: Path = CONFIG_PATH):
    """Keep Karabiner off these keyboards for the duration of the block."""
    if not product_ids or not path.exists():
        yield False
        return
    original = path.read_text(encoding="utf-8")
    cfg = json.loads(original)
    undo = ignore_devices(cfg, vendor_id, product_ids)
    if not undo:
        yield False
        return
    ours = json.dumps(cfg, indent=4, ensure_ascii=False) + "\n"
    state = {"undo": undo, "original": original, "ours_sha": _sha(ours)}
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps(state), encoding="utf-8")
    _write_text(path, ours)
    try:
        yield True
    finally:
        _put_back(path, state)
        marker.unlink(missing_ok=True)
