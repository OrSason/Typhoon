# Changelog

All notable changes to Typhoon are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).
See [docs/VERSIONING.md](docs/VERSIONING.md) for how versions are decided.

## [Unreleased]

## [0.7.0] - 2026-12-10

### Changed
- macOS: the "This computer has the controls" notice is now the same styled
  card as on Windows, at the top centre under the menu bar, instead of a
  system notification. It is a borderless non-activating `NSPanel`
  (`typhoon/mac_popup.py`) that ignores the mouse, shows on every Space and
  fades in and out; it falls back to the old notification if it fails.
- The card drawing moved to `typhoon/popup_art.py`, shared by both platforms
  and drawn at the screen's backing scale on Retina. The Windows card is
  pixel-identical to 0.6.0. Without the Segoe icon font (macOS) the keyboard
  icon is drawn.

## [0.6.0] - 2026-12-10

### Added
- "This computer has the controls": when the Logitech keyboard or mouse arrive
  on this computer (by a Typhoon switch from either side, or the Easy-Switch
  button), a small popup says so for a few seconds. Arrival is a HID++ device
  that is listed again after being gone at least 3 s (`logi.ArrivalWatch`,
  polled once a second); a mouse arriving with the keyboard is one notice.
  Needs `logi_switch_to`; turn it off with `"controls_notice": false`.
- Windows draws its own non-activating popup at the top centre of the screen (`typhoon/popup_win.py`):
  the tray balloon was logged but never appeared on Windows 11, and a Tk window
  took keyboard focus. macOS uses a normal notification (not yet tried on a Mac).

## [0.5.5] - 2026-12-10

### Fixed
- Windows: the fix hotkey retyped garbled text (lost words, wrong or missing
  characters) whenever the monitor or keyboard/mouse switch hotkey was bound.
  Those hotkeys used `keyboard.add_hotkey(..., suppress=True)`, which makes the
  library hold back every Ctrl and Alt press system-wide and re-send it later;
  the late presses landed inside the replacement typing. Hotkeys that end in a
  real key now swallow only that key while their modifiers are held
  (`typhoon/chord.py`), and Ctrl/Alt always pass straight through.

## [0.5.4] - 2026-12-08

### Fixed
- macOS: the monitor hotkey stopped switching for good after Typhoon quit or
  crashed while the display was handed off and the display then came back on
  by itself. `display_off.json` still named it, re-enabling an already-on
  display fails, so every press (and every startup) only retried
  "back on -> False". A display that is already showing a picture now counts
  as on, and the handed-off state is cleared.

## [0.5.3] - 2026-12-07

### Fixed
- macOS: Typhoon crashed (`SIGTRAP` in `CFRunLoopAddSource`) on the second
  keyboard/mouse switch after a launch, and again on quit (`hid_exit`).
  hidapi was initialised on the first switch's worker thread and bound to that
  thread's run loop, which was freed when the thread ended; the next
  `enumerate()` after the Logitech devices reconnected scheduled them on it.
  hidapi is now initialised once on the main thread at startup
  (`logi.prepare()`), and a worker that would initialise it raises instead.

## [0.5.2] - 2026-12-07

### Fixed
- Logitech switch: a device whose lookups all time out is closed, found again
  and reopened, up to 3 times, instead of giving up after one resend on the
  same handle. The MX Keys still stayed on this computer on 0.5.1
  (`no change-host feature (timeout)` right after Karabiner let go). The
  channel change is still sent only once, and the log adds `(attempt N)` when
  a retry was needed.

## [0.5.1] - 2026-12-05

### Fixed
- Logitech switch: a HID++ lookup that gets no answer is sent once more. The
  MX Keys, right after Karabiner lets go of it, sometimes missed the first
  request and stayed on this computer (2 of 7 switches on the Mac).
- macOS: the keyboard-and-mouse switch runs one worker at a time. Holding
  ⌃⌥N past key repeat started several at once, all editing `karabiner.json`.
- macOS: the packaged app's fix-layout shortcut deleted the text and typed
  nothing (`LookupError: unknown encoding: utf-16-le` in `Typer.write`), #8.

## [0.5.0] - 2026-12-05

### Added
- macOS: `monitor_display` config key. When set to a display's name (e.g.
  `"Redmi 30 HFCW"`), the monitor switch turns off only that display's signal
  instead of sleeping every display. It turns back on by itself after
  `monitor_return_after` seconds (default 10) so the other computer's switch
  hotkey alone brings the monitor back; pressing again (menu: **Take monitor
  back**) turns it on sooner. Typhoon also turns it back on at quit and at the
  next start, since macOS keeps the display off after the process exits.
- `logi_switch_to` config key: the monitor switch also moves Bluetooth
  Logitech Easy-Switch keyboards and mice to that channel (HID++ 2.0 feature
  0x1814, `typhoon/logi.py`), on both macOS and Windows. Adds `hidapi`.
- `logi_hotkey` config key (default `ctrl+alt+n`, ⌃⌥N on macOS): moves only
  the keyboards and mice to `logi_switch_to`, leaving the monitor where it is.
  Also in the tray menu as **Switch keyboard and mouse only**.
- Windows: `monitor_return_after` wakes the display again after the switch so
  the next switch from the other computer finds a picture; switch results and
  errors are logged to `typhoon.log` next to `config.json`.
- macOS: while switching, Typhoon briefly marks the Logitech keyboard ignored
  in Karabiner-Elements (which otherwise holds it exclusively) and restores
  `karabiner.json` byte for byte afterwards (`typhoon/karabiner.py`).

## [0.4.1] - 2026-12-04

### Fixed
- Windows: settings changed in the built `Typhoon.exe` (hotkey, Enabled) were
  lost on restart. The one-file exe unpacks to a temporary folder and
  `config.json` was written there; it now lives in `%APPDATA%\Typhoon`. A
  source run still keeps it at the project root.

## [0.4.0] - 2026-12-04

### Added
- Monitor-switch hotkey (default `Ctrl+Alt+M`, config key `monitor_hotkey`) and
  a matching tray / menu-bar item, for two computers sharing one monitor. It
  cuts this computer's display signal so the monitor's auto-scan moves to the
  other one (`typhoon/monitor.py`). Written for a monitor that ignores DDC/CI
  input-select commands.

## [0.3.0] - 2026-11-29

### Added
- macOS support: menu-bar app built on a Quartz event tap (`typhoon/mac_app.py`,
  `mac_input.py`, `mac_keys.py`), default hotkey `⌃⌥⌘` (fires on release).
- Input-source switch after a fix on macOS via the Text Input Sources API
  (`typhoon/mac_lang.py`).
- "Start at login" on macOS via a per-user LaunchAgent; also
  `python -m typhoon.autostart on [--app PATH]|off|status`.
- `build.py` produces `dist/Typhoon.app` (menu-bar only) on macOS; `--install`
  copies it to `~/Applications`. It signs with the "Typhoon Local Signing"
  identity when present, so the Accessibility grant survives rebuilds.
- `scripts/make-signing-cert.sh` creates that self-signed identity in the login
  keychain.
- On macOS the typed buffer also resets on a click, on any ⌃/⌥/⌘ shortcut and
  when the frontmost app changes.
- macOS Hebrew layout's geresh (`׳`, on the W key) converts to `w`.

### Changed
- `autostart.py` imports `winreg` lazily so the module loads on every OS.
- On macOS the config lives in `~/Library/Application Support/Typhoon/`.
- `requirements.txt` uses platform markers (`keyboard` on Windows, PyObjC on macOS).

## [0.2.0] - 2026-06-27

### Added
- Single SemVer source of truth in `typhoon/__init__.py` (`__version__`),
  surfaced everywhere the app presents itself.
- `python main.py --version` (and `-V`) prints `Typhoon <version>` and exits
  without loading the Windows keyboard/tray libraries.
- Version shown in the tray-icon tooltip and as a header item in the
  right-click menu.
- `docs/VERSIONING.md` documenting the patch/minor/major rules and release flow.
- This changelog.

## [0.1.0] - 2026-06-08

### Added
- Initial release: Windows background tray app that rewrites the last typed
  segment into the correct keyboard layout (Hebrew ⇄ English) on a global
  hotkey, with auto-detection of direction.
- Configurable, rebindable hotkey (default `Ctrl+Alt+Win`), persisted to
  `config.json`.
- Optional input-language switch after a fix so the next keystrokes use the
  right layout.
- "Start with Windows" run-at-login toggle (per-user `Run` registry key).
- PyInstaller one-file build (`build.py`) producing a standalone `Typhoon.exe`.

[Unreleased]: https://github.com/OrSason/Typhoon/compare/v0.5.1...HEAD
[0.5.1]: https://github.com/OrSason/Typhoon/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/OrSason/Typhoon/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/OrSason/Typhoon/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/OrSason/Typhoon/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/OrSason/Typhoon/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/OrSason/Typhoon/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/OrSason/Typhoon/releases/tag/v0.1.0
