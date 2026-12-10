"""Typhoon application: keyboard hooks, global hotkey, and system-tray icon.

Run with ``python main.py``. The app sits in the tray; press the configured
hotkey (default ``Ctrl+Alt+Space``) to rewrite the last thing you typed into
the other keyboard layout.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

import keyboard
import pystray
from PIL import Image

from . import __version__, autostart, chord, config, icon, layout, logi, monitor, popup_win, winlang
from .tracker import TypedBuffer

log = logging.getLogger("typhoon")
LOG_PATH = config.DATA_DIR / "typhoon.log"


class TyphoonApp:
    def __init__(self) -> None:
        self.cfg = config.load()
        self.buffer = TypedBuffer()
        self.enabled = bool(self.cfg["enabled"])
        # While we programmatically send keystrokes, ignore the events they
        # generate so they don't corrupt the buffer.
        self._replacing = threading.Lock()
        self._suppress = False
        self.icon: pystray.Icon | None = None
        self._hotkey_handle = None
        self._monitor_handle = None
        self._logi_handle = None
        self._switching_monitor = threading.Lock()

    # ----- keyboard handling -------------------------------------------------

    def _on_key(self, event: keyboard.KeyboardEvent) -> None:
        if self._suppress or event.event_type != "down":
            return
        # Ignore keys pressed while Ctrl/Alt/Win are held: that's a shortcut
        # (e.g. our own hotkey), not text. Without this the hotkey's Space
        # leaks into the buffer and corrupts the first replacement.
        if self._modifier_held():
            return
        # ``event.name`` is the logical key; for printable keys it's the char.
        name = event.name or ""
        char = name if len(name) == 1 else None
        self.buffer.feed_key(name, char)

    @staticmethod
    def _modifier_held() -> bool:
        for mod in ("ctrl", "alt", "left windows", "right windows"):
            try:
                if keyboard.is_pressed(mod):
                    return True
            except (ValueError, KeyError):
                pass
        return False

    # Modifier keys that may be held down when the hotkey fires; we force them
    # up before sending synthetic input so they don't get stuck or alter it.
    _MODIFIERS = (
        "ctrl", "left ctrl", "right ctrl",
        "alt", "left alt", "right alt", "alt gr",
        "shift", "left shift", "right shift",
        "left windows", "right windows",
    )

    def _release_modifiers(self) -> None:
        for mod in self._MODIFIERS:
            try:
                keyboard.release(mod)
            except (ValueError, KeyError):
                # Not every name exists on every layout/keyboard — ignore.
                pass

    def _replace_last_segment(self) -> None:
        """Rewrite the buffered text into the other layout, in place."""
        if not self.enabled:
            return
        # Serialize replacements; ignore re-triggers while one is in flight.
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

            delay = float(self.cfg["send_delay"])
            self._suppress = True
            try:
                # The hotkey is still physically held (e.g. Ctrl+Alt), so let
                # go of the modifiers first — otherwise our backspaces become
                # Ctrl+Backspace and typed chars get modified.
                self._release_modifiers()
                time.sleep(0.01)
                # Delete what's there, then type the corrected text.
                for _ in range(len(original)):
                    keyboard.send("backspace")
                    time.sleep(delay)
                # restore_state_after=False is critical: the default re-presses
                # the modifiers we just released, which leaves Ctrl "stuck".
                keyboard.write(fixed, delay=delay, restore_state_after=False)
            finally:
                # Let the OS drain our synthetic events before re-listening.
                time.sleep(0.02)
                self._suppress = False

            self.buffer.set(fixed)

            # The layout was wrong, so switch the focused window to the target
            # language too — that way your *next* keystrokes come out right.
            if self.cfg.get("switch_language", True):
                winlang.switch("en" if direction == "he2en" else "he")
        finally:
            self._replacing.release()

    # ----- monitor switch ----------------------------------------------------

    @staticmethod
    def _is_pressed(name: str) -> bool:
        try:
            return bool(keyboard.is_pressed(name))
        except (ValueError, KeyError):
            return False

    def _switch_monitor(self, *_args) -> None:
        # Waits on key releases, so keep it off the keyboard-hook thread.
        threading.Thread(target=self._switch_monitor_worker, daemon=True).start()

    def _switch_monitor_worker(self) -> None:
        """Cut the display signal so the monitor re-scans to the other computer."""
        if not self._switching_monitor.acquire(blocking=False):
            return
        try:
            # Letting go of the hotkey is input, and input wakes the display
            # again — wait until every key is up before cutting the signal.
            held = set(monitor.hotkey_keys(self.cfg.get("monitor_hotkey") or ""))
            held.update(("ctrl", "alt", "shift", "left windows", "right windows"))
            monitor.wait_released(held, self._is_pressed)
            time.sleep(monitor.SETTLE_SECONDS)
            log.info("monitor switch: display off -> %s", monitor.display_off())
            channel = logi.valid_channel(self.cfg.get("logi_switch_to"))
            if channel is not None:
                for name, result in logi.switch_all(channel).items():
                    log.info("logitech %s: %s", name, result)
            delay = float(self.cfg.get("monitor_return_after") or 0)
            if delay > 0:
                timer = threading.Timer(delay, self._wake_display)
                timer.daemon = True
                timer.start()
        except Exception:
            log.exception("monitor switch failed")
        finally:
            self._switching_monitor.release()

    @staticmethod
    def _wake_display() -> None:
        """Signal back on while the monitor shows the other computer, ready for the next switch."""
        try:
            log.info("monitor switch: display back on (auto-return) -> %s", monitor.display_on())
        except Exception:
            log.exception("display wake failed")

    def _switch_peripherals(self, *_args) -> None:
        threading.Thread(target=self._switch_peripherals_worker, daemon=True).start()

    def _switch_peripherals_worker(self) -> None:
        """Move only the Logitech keyboards and mice; the monitor stays here."""
        channel = logi.valid_channel(self.cfg.get("logi_switch_to"))
        if channel is None:
            log.warning("peripheral switch: logi_switch_to is not set")
            return
        if not self._switching_monitor.acquire(blocking=False):
            return
        try:
            # A key still down when the keyboard leaves never sends its release
            # here and would stay stuck, so wait until every key is up.
            held = set(monitor.hotkey_keys(self.cfg.get("logi_hotkey") or ""))
            held.update(("ctrl", "alt", "shift", "left windows", "right windows"))
            monitor.wait_released(held, self._is_pressed)
            time.sleep(monitor.SETTLE_SECONDS)
            for name, result in logi.switch_all(channel).items():
                log.info("peripheral switch: logitech %s: %s", name, result)
        except Exception:
            log.exception("peripheral switch failed")
        finally:
            self._switching_monitor.release()

    def _register_logi_hotkey(self) -> None:
        """Bind ``cfg['logi_hotkey']``; an empty or invalid value binds nothing."""
        self._unbind(self._logi_handle)
        self._logi_handle = None
        hotkey = (self.cfg.get("logi_hotkey") or "").strip()
        if not hotkey or logi.valid_channel(self.cfg.get("logi_switch_to")) is None:
            return
        try:
            self._logi_handle = self._bind(hotkey, self._switch_peripherals)
        except ValueError:
            self._logi_handle = None

    def _register_monitor_hotkey(self) -> None:
        """Bind ``cfg['monitor_hotkey']``; an empty or invalid value binds nothing."""
        self._unbind(self._monitor_handle)
        self._monitor_handle = None
        hotkey = (self.cfg.get("monitor_hotkey") or "").strip()
        if not hotkey:
            return
        try:
            self._monitor_handle = self._bind(hotkey, self._switch_monitor)
        except ValueError:
            # Unknown key name in config.json: leave the tray item as the way in.
            self._monitor_handle = None

    def _start_controls_watch(self) -> None:
        """Announce the Logitech keyboard/mouse arriving here (see ``logi.ArrivalWatch``)."""
        if not self.cfg.get("controls_notice", True):
            return
        if logi.valid_channel(self.cfg.get("logi_switch_to")) is None:
            return
        threading.Thread(
            target=logi.watch_arrivals, args=(self._controls_arrived,), daemon=True
        ).start()

    def _controls_arrived(self) -> None:
        # Our own popup: tray balloons were logged but never seen on Windows 11.
        log.info("controls arrived: %s", logi.CONTROLS_MESSAGE)
        popup_win.show(logi.CONTROLS_MESSAGE, logi.NOTICE_SECONDS, logi.CONTROLS_SUBTITLE)

    # ----- tray icon ---------------------------------------------------------

    def _make_image(self) -> Image.Image:
        return icon.make_image(self.enabled)

    def _refresh_icon(self) -> None:
        if self.icon is not None:
            self.icon.icon = self._make_image()
            self.icon.title = (
                f"Typhoon v{__version__} — {'on' if self.enabled else 'off'}"
            )

    def _toggle(self, *_args) -> None:
        self.enabled = not self.enabled
        self.cfg["enabled"] = self.enabled
        config.save(self.cfg)
        self._refresh_icon()
        if self.icon is not None:
            self.icon.update_menu()

    def _toggle_autostart(self, *_args) -> None:
        autostart.toggle()
        if self.icon is not None:
            self.icon.update_menu()

    def _quit(self, *_args) -> None:
        keyboard.unhook_all()
        if self.icon is not None:
            self.icon.stop()

    def _menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(f"Typhoon v{__version__}", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Enabled",
                self._toggle,
                checked=lambda _item: self.enabled,
            ),
            pystray.MenuItem(
                "Start with Windows",
                self._toggle_autostart,
                checked=lambda _item: autostart.is_enabled(),
            ),
            pystray.MenuItem(
                lambda _item: f"Change hotkey  ({self.cfg['hotkey']})",
                self._change_hotkey,
            ),
            pystray.MenuItem(
                lambda _item: "Switch monitor to other computer"
                + (f"  ({self.cfg['monitor_hotkey']})" if self._monitor_handle else ""),
                self._switch_monitor,
            ),
            pystray.MenuItem(
                lambda _item: "Switch keyboard and mouse only"
                + (f"  ({self.cfg['logi_hotkey']})" if self._logi_handle else ""),
                self._switch_peripherals,
                visible=lambda _item: logi.valid_channel(self.cfg.get("logi_switch_to")) is not None,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self._quit),
        )

    # ----- hotkey (re)binding ------------------------------------------------

    # Never ``add_hotkey(..., suppress=True)``: it makes the keyboard library
    # hold back and re-send every Ctrl/Alt press system-wide, and those late
    # presses garbled the fixer's retyped text. See ``typhoon/chord.py``.

    @staticmethod
    def _bind(hotkey: str, callback) -> Callable[[], None]:
        """Bind ``hotkey`` and return a function that unbinds it.

        A hotkey that ends in a real key (``ctrl+alt+m``) swallows only that
        key, and only while its modifiers are held. A modifiers-only hotkey
        (``ctrl+alt+windows``) suppresses nothing. Raises ``ValueError`` for
        an unknown key name.
        """
        parsed = chord.split_chord(hotkey)
        if parsed is None:
            return keyboard.add_hotkey(hotkey, callback, suppress=False)
        mods, key = parsed

        def fire() -> None:
            # Runs inside the OS keyboard hook: hand off so it never blocks it.
            threading.Thread(target=callback, daemon=True).start()

        gate = chord.ChordGate(mods, TyphoonApp._is_pressed, fire)
        return keyboard.hook_key(
            key, lambda e: gate(e.event_type == keyboard.KEY_DOWN), suppress=True
        )

    @staticmethod
    def _unbind(handle) -> None:
        if handle is None:
            return
        try:
            handle()
        except (KeyError, ValueError):
            pass

    def _register_hotkey(self) -> None:
        """(Re)bind the global hotkey from ``self.cfg['hotkey']``."""
        self._unbind(self._hotkey_handle)
        self._hotkey_handle = None
        self._hotkey_handle = self._bind(self.cfg["hotkey"], self._replace_last_segment)

    def _change_hotkey(self, *_args) -> None:
        # read_hotkey() blocks, so capture on a worker thread.
        threading.Thread(target=self._capture_hotkey, daemon=True).start()

    def _capture_hotkey(self) -> None:
        if self.icon is not None:
            self.icon.notify("Press the new shortcut now…", "Typhoon")
        try:
            new_hotkey = keyboard.read_hotkey(suppress=False)
        except Exception:
            return
        if not new_hotkey or new_hotkey.lower() in ("esc", "escape"):
            return
        self.cfg["hotkey"] = new_hotkey
        config.save(self.cfg)
        self._register_hotkey()
        if self.icon is not None:
            self.icon.notify(f"Hotkey set to: {new_hotkey}", "Typhoon")
            self.icon.update_menu()

    # ----- lifecycle ---------------------------------------------------------

    def run(self) -> None:
        keyboard.hook(self._on_key)
        self._register_hotkey()
        self._register_monitor_hotkey()
        self._register_logi_hotkey()
        self._start_controls_watch()
        self.icon = pystray.Icon(
            "typhoon",
            self._make_image(),
            f"Typhoon v{__version__} — {'on' if self.enabled else 'off'}",
            self._menu(),
        )
        self.icon.run()


def _setup_logging() -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(LOG_PATH, encoding="utf-8")],
    )


def main() -> None:
    _setup_logging()
    log.info("Typhoon %s starting", __version__)
    TyphoonApp().run()
