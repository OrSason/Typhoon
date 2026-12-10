"""Typhoon for macOS: Quartz event tap, global hotkey, and menu-bar icon.

Needs Accessibility permission (System Settings > Privacy & Security >
Accessibility) for the app or interpreter that runs it.
"""

from __future__ import annotations

import fcntl
import logging
import subprocess
import sys
import threading
import time

import AppKit
import pystray
from PyObjCTools import AppHelper

from . import __version__, autostart, config, icon, karabiner, layout, logi, mac_display, mac_lang, monitor
from .mac_input import (
    FLAGS_CHANGED,
    KEY_DOWN,
    MOUSE_DOWN,
    KeyTap,
    Typer,
    accessibility_trusted,
    input_monitoring_granted,
    wait_modifiers_released,
)
from .mac_keys import KEYCODE_NAMES, display_hotkey, format_hotkey, mods_from_flags, parse_hotkey
from .tracker import TypedBuffer

log = logging.getLogger("typhoon")

_ACCESSIBILITY_URL = (
    "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
)
_TEXT_BLOCKING_MODS = frozenset({"ctrl", "alt", "cmd"})
_TOGGLE_DEBOUNCE = 1.5
_HANDED_OFF_PATH = config.DATA_DIR / "display_off.json"
_KARABINER_MARKER = config.DATA_DIR / "karabiner_release.json"
_KARABINER_WAIT = 3.0


class TyphoonMacApp:
    def __init__(self) -> None:
        self.cfg = config.load()
        self.buffer = TypedBuffer()
        self.enabled = bool(self.cfg["enabled"])
        self._replacing = threading.Lock()
        self._typer = Typer()
        self._tap = KeyTap(self._on_event)
        self.icon: pystray.Icon | None = None
        self._hk_mods, self._hk_key = self._parse_cfg_hotkey()
        self._mon_mods, self._mon_key = self._parse_monitor_hotkey()
        self._per_mods, self._per_key = self._parse_monitor_hotkey("logi_hotkey")
        self._switching_monitor = threading.Lock()
        self._switching_peripherals = threading.Lock()
        self._handed_off: int | None = None
        self._last_toggle = 0.0
        self._armed = False
        self._capturing = False
        self._cap_mods: frozenset[str] = frozenset()
        self._front_pid: int | None = None

    def _parse_cfg_hotkey(self) -> tuple[frozenset[str], str | None]:
        try:
            return parse_hotkey(self.cfg["hotkey"])
        except ValueError:
            log.warning("invalid hotkey %r, using default", self.cfg["hotkey"])
            self.cfg["hotkey"] = config.DEFAULTS["hotkey"]
            return parse_hotkey(self.cfg["hotkey"])

    def _parse_monitor_hotkey(self, setting: str = "monitor_hotkey") -> tuple[frozenset[str], str | None]:
        """A switch hotkey from *setting*; ``(frozenset(), None)`` means it is off."""
        hotkey = (self.cfg.get(setting) or "").strip()
        if not hotkey:
            return frozenset(), None
        try:
            mods, key = parse_hotkey(hotkey)
        except ValueError:
            log.warning("invalid %s %r, switch hotkey disabled", setting, hotkey)
            return frozenset(), None
        if key is None or not mods:
            log.warning("%s %r needs modifiers and a key; disabled", setting, hotkey)
            return frozenset(), None
        return mods, key

    # ----- keyboard handling (main thread) -----------------------------------

    def _on_event(self, etype: int, keycode: int, flags: int, char: str) -> bool:
        if etype in MOUSE_DOWN:
            self.buffer.reset()
            self._armed = False
            return False
        mods = mods_from_flags(flags)
        if etype == FLAGS_CHANGED:
            self._on_flags(mods)
            return False
        if etype != KEY_DOWN:
            return False
        name = KEYCODE_NAMES.get(keycode)
        if self._capturing:
            self._finish_capture(mods, name)
            return True
        self._armed = False
        if self._hk_key is not None and name == self._hk_key and mods == self._hk_mods:
            self._trigger()
            return True
        if self._mon_key is not None and name == self._mon_key and mods == self._mon_mods:
            self._switch_monitor()
            return True
        if self._per_key is not None and name == self._per_key and mods == self._per_mods:
            self._switch_peripherals()
            return True
        self._reset_if_app_changed()
        if mods & _TEXT_BLOCKING_MODS:
            self.buffer.reset()
            return False
        single = char if len(char) == 1 else None
        self.buffer.feed_key(name or (single or ""), single)
        return False

    def _reset_if_app_changed(self) -> None:
        app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        pid = app.processIdentifier() if app is not None else None
        if pid != self._front_pid:
            self._front_pid = pid
            self.buffer.reset()

    def _on_flags(self, mods: frozenset[str]) -> None:
        if self._capturing:
            if mods:
                self._cap_mods = self._cap_mods | mods
            elif self._cap_mods:
                self._finish_capture(self._cap_mods, None)
            return
        if self._hk_key is not None:
            return
        if mods == self._hk_mods:
            self._armed = True
        elif not mods and self._armed:
            self._armed = False
            self._trigger()
        elif not mods <= self._hk_mods:
            self._armed = False

    def _trigger(self) -> None:
        threading.Thread(target=self._replace_last_segment, daemon=True).start()

    # ----- replacement (worker thread) ---------------------------------------

    def _replace_last_segment(self) -> None:
        if not self.enabled:
            return
        if not self._replacing.acquire(blocking=False):
            return
        try:
            original = self.buffer.text
            if not original.strip():
                return
            direction = layout.detect_direction(original)
            fixed = layout.convert(original, direction)
            if fixed == original:
                return
            wait_modifiers_released()
            delay = float(self.cfg["send_delay"])
            self._typer.backspace(len(original), delay)
            self._typer.write(fixed, delay)
            self.buffer.set(fixed)
            log.info("fixed %d chars (%s)", len(original), direction)
            if self.cfg.get("switch_language", True):
                AppHelper.callAfter(self._switch_lang, "en" if direction == "he2en" else "he")
        except Exception:
            log.exception("replacement failed")
        finally:
            self._replacing.release()

    def _switch_lang(self, lang: str) -> None:
        ok = mac_lang.switch(lang)
        log.info("input source -> %s: %s (now %s)", lang, ok, mac_lang.current_id())

    # ----- monitor switch (worker thread) ------------------------------------

    def _switch_monitor(self, *_args) -> None:
        if (self.cfg.get("monitor_display") or "").strip():
            AppHelper.callAfter(self._toggle_display)
        else:
            threading.Thread(target=self._switch_monitor_worker, daemon=True).start()

    def _toggle_display(self) -> None:
        """Hand the configured display to the other computer, or take it back (main thread)."""
        now = time.monotonic()
        if now - self._last_toggle < _TOGGLE_DEBOUNCE:
            return
        self._last_toggle = now
        try:
            if self._handed_off is not None:
                self._display_back_on("hotkey")
            else:
                name = self.cfg["monitor_display"]
                displays = mac_display.active_displays()
                display_id = monitor.match_display(name, displays)
                if display_id is None:
                    log.warning("monitor switch: no display named %r in %s", name, displays)
                elif len(displays) < 2:
                    log.warning("monitor switch: %r is the only display, not turning it off", name)
                else:
                    ok = mac_display.set_enabled(display_id, False)
                    log.info("monitor switch: display %d (%s) off -> %s", display_id, name, ok)
                    if ok:
                        self._handed_off = display_id
                        monitor.save_handed_off(_HANDED_OFF_PATH, display_id)
                        self._switch_peripherals()
                        delay = float(self.cfg.get("monitor_return_after") or 0)
                        if delay > 0:
                            AppHelper.callLater(delay, self._auto_return, display_id)
        except Exception:
            log.exception("monitor switch failed")
        self._update_menu()

    def _switch_peripherals(self, *_args) -> None:
        threading.Thread(target=self._switch_peripherals_worker, daemon=True).start()

    def _switch_peripherals_worker(self) -> None:
        """Move Logitech keyboards and mice to the other computer's Easy-Switch channel."""
        channel = logi.valid_channel(self.cfg.get("logi_switch_to"))
        if channel is None:
            return
        if not self._switching_peripherals.acquire(blocking=False):
            return
        try:
            wait_modifiers_released()
            time.sleep(monitor.SETTLE_SECONDS)
            keyboards = logi.keyboard_product_ids()
            with karabiner.released(logi.LOGITECH_VID, keyboards, _KARABINER_MARKER) as freed:
                if freed:
                    log.info("karabiner: released %s", [hex(pid) for pid in keyboards])
                results = logi.switch_all(channel, open_timeout=_KARABINER_WAIT if freed else 0.0)
            for name, result in results.items():
                log.info("logitech %s: %s", name, result)
        except Exception:
            log.exception("logitech switch failed")
        finally:
            self._switching_peripherals.release()

    def _auto_return(self, display_id: int) -> None:
        """Turn the display back on once the monitor has settled on the other computer."""
        if self._handed_off == display_id:
            self._display_back_on("auto-return")
            self._update_menu()

    def _display_back_on(self, reason: str) -> bool:
        display_id = self._handed_off
        if display_id is None:
            return True
        ok = mac_display.set_enabled(display_id, True)
        log.info("monitor switch: display %d back on (%s) -> %s", display_id, reason, ok)
        if not ok and display_id in (d for d, _name in mac_display.active_displays()):
            log.info("monitor switch: display %d is already on, clearing the handed-off state", display_id)
            ok = True
        if ok:
            self._handed_off = None
            monitor.save_handed_off(_HANDED_OFF_PATH, None)
        return ok

    def _restore_leftover_display(self) -> None:
        """Re-enable a display a previous run turned off and never brought back."""
        if karabiner.recover(_KARABINER_MARKER):
            log.info("karabiner: restored a release a previous run left behind")
        display_id = monitor.load_handed_off(_HANDED_OFF_PATH)
        if display_id is not None:
            self._handed_off = display_id
            self._display_back_on("startup")

    def _switch_monitor_worker(self) -> None:
        """Sleep the display so the monitor re-scans to the other computer."""
        if not self._switching_monitor.acquire(blocking=False):
            return
        try:
            # Key releases are input and would wake the display again.
            wait_modifiers_released()
            time.sleep(monitor.SETTLE_SECONDS)
            log.info("monitor switch: display off -> %s", monitor.display_off())
            self._switch_peripherals_worker()
        except Exception:
            log.exception("monitor switch failed")
        finally:
            self._switching_monitor.release()

    # ----- hotkey capture ----------------------------------------------------

    def _change_hotkey(self, *_args) -> None:
        self._cap_mods = frozenset()
        self._capturing = True
        self._notify("Press the new shortcut now (Esc cancels)")

    def _finish_capture(self, mods: frozenset[str], key: str | None) -> None:
        self._capturing = False
        self._cap_mods = frozenset()
        if key == "esc" and not mods:
            return
        if key is not None and not mods:
            self._notify("A shortcut needs at least one modifier (⌃ ⌥ ⇧ ⌘)")
            return
        self.cfg["hotkey"] = format_hotkey(mods, key)
        self._hk_mods, self._hk_key = mods, key
        config.save(self.cfg)
        self._notify(f"Hotkey set to {display_hotkey(self.cfg['hotkey'])}")
        self._update_menu()

    # ----- permissions -------------------------------------------------------

    def _start_tap(self) -> None:
        if self._tap.start():
            log.info("event tap running, hotkey %s", self.cfg["hotkey"])
            self._update_menu()
            return
        self._update_menu()
        AppHelper.callLater(3.0, self._start_tap)

    def _open_accessibility(self, *_args) -> None:
        accessibility_trusted(prompt=True)
        subprocess.run(["open", _ACCESSIBILITY_URL], check=False)

    # ----- tray icon (main thread) -------------------------------------------

    def _notify(self, message: str) -> None:
        if self.icon is None:
            return
        try:
            self.icon.notify(message, "Typhoon")
        except Exception:
            log.debug("notify failed", exc_info=True)

    def _start_controls_watch(self) -> None:
        """Announce the Logitech keyboard/mouse arriving here. Needs ``logi.prepare()`` first."""
        if not self.cfg.get("controls_notice", True):
            return
        threading.Thread(
            target=logi.watch_arrivals, args=(self._controls_arrived,), daemon=True
        ).start()

    def _controls_arrived(self) -> None:
        log.info("controls arrived: %s", logi.CONTROLS_MESSAGE)
        AppHelper.callAfter(self._show_controls_popup)

    def _show_controls_popup(self) -> None:
        """The styled top-centre popup (main thread); a plain notification if it fails."""
        try:
            from . import mac_popup

            mac_popup.show(logi.CONTROLS_MESSAGE, logi.NOTICE_SECONDS, logi.CONTROLS_SUBTITLE)
        except Exception:
            log.exception("styled popup failed; falling back to a notification")
            self._notify(logi.CONTROLS_MESSAGE)

    def _update_menu(self) -> None:
        if self.icon is not None:
            self.icon.update_menu()

    def _refresh_icon(self) -> None:
        if self.icon is not None:
            self.icon.icon = icon.make_image(self.enabled)
            self.icon.title = self._title()

    def _title(self) -> str:
        return f"Typhoon v{__version__} — {'on' if self.enabled else 'off'}"

    def _toggle(self, *_args) -> None:
        self.enabled = not self.enabled
        self.cfg["enabled"] = self.enabled
        config.save(self.cfg)
        self._refresh_icon()
        self._update_menu()

    def _toggle_autostart(self, *_args) -> None:
        autostart.toggle()
        self._update_menu()

    def _quit(self, *_args) -> None:
        try:
            self._display_back_on("quit")
        except Exception:
            log.exception("could not turn the display back on at quit")
        self._tap.stop()
        if self.icon is not None:
            self.icon.stop()

    def _menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(f"Typhoon v{__version__}", None, enabled=False),
            pystray.MenuItem(
                "⚠ Grant Accessibility access…",
                self._open_accessibility,
                visible=lambda _item: not self._tap.running,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Enabled", self._toggle, checked=lambda _item: self.enabled),
            pystray.MenuItem(
                "Start at login",
                self._toggle_autostart,
                checked=lambda _item: autostart.is_enabled(),
            ),
            pystray.MenuItem(
                lambda _item: f"Change hotkey  ({display_hotkey(self.cfg['hotkey'])})",
                self._change_hotkey,
            ),
            pystray.MenuItem(
                lambda _item: (
                    "Take monitor back"
                    if self._handed_off is not None
                    else "Switch monitor to other computer"
                )
                + (
                    f"  ({display_hotkey(self.cfg['monitor_hotkey'])})"
                    if self._mon_key is not None
                    else ""
                ),
                self._switch_monitor,
            ),
            pystray.MenuItem(
                lambda _item: "Switch keyboard and mouse only"
                + (
                    f"  ({display_hotkey(self.cfg['logi_hotkey'])})"
                    if self._per_key is not None
                    else ""
                ),
                self._switch_peripherals,
                visible=lambda _item: logi.valid_channel(self.cfg.get("logi_switch_to")) is not None,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit Typhoon", self._quit),
        )

    # ----- lifecycle ---------------------------------------------------------

    def run(self) -> None:
        AppKit.NSApplication.sharedApplication().setActivationPolicy_(
            AppKit.NSApplicationActivationPolicyAccessory
        )
        self.icon = pystray.Icon("typhoon", icon.make_image(self.enabled), self._title(), self._menu())
        if not accessibility_trusted(prompt=True):
            log.warning("Accessibility not granted yet; waiting for it")
        if logi.valid_channel(self.cfg.get("logi_switch_to")) is not None:
            log.info("input monitoring granted: %s", input_monitoring_granted(prompt=True))
            try:
                logi.prepare()
                log.info("hidapi ready on the main run loop")
                self._start_controls_watch()
            except Exception:
                log.exception("hidapi init failed")
        AppHelper.callAfter(self._restore_leftover_display)
        AppHelper.callAfter(self._start_tap)
        self.icon.run()


def _single_instance():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    fh = open(config.DATA_DIR / "typhoon.lock", "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    return fh


def _setup_logging() -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if getattr(sys, "frozen", False):
        autostart.MAC_LOG.parent.mkdir(parents=True, exist_ok=True)
        handlers = [logging.FileHandler(autostart.MAC_LOG, encoding="utf-8")]
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def main() -> None:
    _setup_logging()
    lock = _single_instance()
    if lock is None:
        log.info("Typhoon is already running; exiting")
        return
    log.info("Typhoon %s starting (%s)", __version__, sys.executable)
    TyphoonMacApp().run()
