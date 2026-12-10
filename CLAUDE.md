# Typhoon — repo-specific guidance

Background tray / menu-bar app for Windows and macOS that fixes
wrong-keyboard-layout text (Hebrew ⇄ English). Pure Python.

## Commands

### macOS
- **Setup:** `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
- **Run:** `.venv/bin/python main.py` (menu bar; hotkey ⌃⌥⌘, fires on release)
- **Test:** `.venv/bin/python -m pytest`
- **Build + install app:** `.venv/bin/pip install -r requirements-build.txt && .venv/bin/python build.py --install`
  → `dist/Typhoon.app`, copied to `~/Applications/Typhoon.app`. Signed with the
  "Typhoon Local Signing" keychain identity when present (`scripts/make-signing-cert.sh`,
  once per Mac), else ad-hoc.
- **Autostart:** `.venv/bin/python -m typhoon.autostart on --app ~/Applications/Typhoon.app` (`off`, `status`).
- **Log:** `~/Library/Logs/Typhoon.log`. Config: `~/Library/Application Support/Typhoon/config.json`.

### Windows
- **Setup:** `py -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt`
- **Run:** `python main.py` (lives in the system tray; hotkey rewrites last typed text)
- **Test:** `python tests\test_layout.py` (or `pytest`)
- **Log:** `typhoon.log` next to `config.json` (`%APPDATA%\Typhoon` for the exe).
- **Build exe:** `pip install -r requirements-build.txt; python build.py` →
  `dist\Typhoon.exe` (one-file, windowed). `build.py` generates `assets\typhoon.ico`.

## Architecture

- `typhoon/layout.py` — the character maps (`EN_TO_HE` / `HE_TO_EN`) and
  `convert()`. **Pure, unit-tested.** Add new layouts/keys here.
- `typhoon/tracker.py` — `TypedBuffer`, the pure keystroke buffer + reset rules.
- `typhoon/config.py` — reads/writes `config.json` (git-ignored, user-local).
  `data_dir()` picks the folder: project root for a Windows source run,
  `%APPDATA%\Typhoon` for the frozen exe (its `__file__` is in a temp unpack
  folder), `~/Library/Application Support/Typhoon` on macOS.
- `typhoon/autostart.py` — run at login: `HKCU\...\Run` on Windows, a
  LaunchAgent on macOS. Path is rewritten on each enable.
- `typhoon/monitor.py` — shared-monitor switch: `display_off()` (Windows
  `SC_MONITORPOWER`, macOS `pmset displaysleepnow`) plus pure key-release
  helpers. Both app modules bind `monitor_hotkey` to it. On macOS a set
  `monitor_display` instead toggles just that display via `mac_display.py`
  (private `CGSConfigureDisplayEnabled`, main thread). The off state outlives
  the process, so `display_off.json` records it and quit/startup turn it back on;
  `monitor_return_after` re-enables it on a timer.
- `typhoon/logi.py` — Logitech Easy-Switch over HID++ 2.0 (`hidapi`, Bluetooth
  only, device index 0xFF, feature 0x1814). Message build/parse is pure and
  tested with a fake device. Both monitor switches call `switch_all(logi_switch_to)`.
  macOS needs Input Monitoring to open the keyboard (the mouse opens without it).
  hidapi seizes devices on macOS by default; `logi._hid()` switches it to shared.
- Controls notice: `logi.ArrivalWatch` / `watch_arrivals()` poll the HID++ device
  list once a second; a device back after >= 3 s away means the keyboard/mouse
  arrived here (measured on Windows: a device on the other host drops out of
  `hid.enumerate`). Windows shows it with `typhoon/popup_win.py`, a Win32
  `WS_EX_NOACTIVATE` popup: tray balloons never appeared there, and a Tk window
  stole focus. Never show anything that can take focus while the user types.
  The card is drawn once in `typhoon/popup_art.py` (pure Pillow, shared);
  macOS shows it in a non-activating `NSPanel` (`typhoon/mac_popup.py`, main
  thread only). `tests/test_mac_popup.py` checks that contract with fake AppKit.
- `typhoon/karabiner.py` — Karabiner-Elements seizes remapped keyboards
  (`kIOReturnExclusiveAccess`). `released()` marks them `ignore` in the selected
  profile around the switch and writes the original bytes back; a marker file
  lets the next start `recover()` after a crash. Tests never touch the real config.
- `typhoon/icon.py` — `make_image()`, the tray/app icon (shared with `build.py`).
- Windows: `typhoon/app.py` (the only module touching `keyboard`/`pystray` there)
  and `typhoon/winlang.py` (`WM_INPUTLANGCHANGEREQUEST`).
- macOS: `typhoon/mac_app.py` (hotkey state machine + menu bar),
  `mac_input.py` (Quartz event tap on the main run loop + marked synthetic
  typing), `mac_keys.py` (pure keycodes / hotkey parsing), `mac_lang.py`
  (TIS input-source switch, main thread only).
- `main.py` picks `mac_app` or `app` by `sys.platform`.

## Conventions

- Keep keyboard/tray side-effects in the platform app modules; keep `layout.py`,
  `tracker.py` and `mac_keys.py` free of hardware libs so they stay testable.
- `config.json` is local-only — never commit it (already in `.gitignore`).
- Windows: synthetic keystrokes must not feed back into the buffer (`_suppress`).
  macOS: they carry `mac_input.MARKER` in `kCGEventSourceUserData`, which the
  tap passes through.
- macOS: AppKit and TIS calls go on the main thread (`AppHelper.callAfter`);
  replacement typing runs on a worker thread so the tap never times out.

## After a feature merges: rebuild and relaunch

A merged PR does not change what is running. The tray/menu-bar icon is the
process started at login, from whatever the code was *then*.

1. `git checkout main && git pull --ff-only` — rebuild from the updated main.
2. Rebuild (`python build.py`, plus `--install` on macOS).
3. **The running app is the user's, not yours — don't kill it.** Ask them to
   quit it from the menu and relaunch, then confirm the *live* app converts with
   the new behaviour.

- Windows: login starts whatever path the `HKCU\...\Run` key holds; re-apply the
  toggle if the build moved.
- macOS: with the "Typhoon Local Signing" identity, the Accessibility grant
  survives rebuilds (the requirement is identifier + certificate leaf). An
  **ad-hoc** build is pinned to its cdhash: each rebuild is a new app, and
  toggling or re-adding it in Settings does **not** fix that. Run
  `tccutil reset Accessibility io.github.orsason.typhoon`, relaunch, and have the
  user allow it again. Check with `codesign -d -r- ~/Applications/Typhoon.app`
  and the log line "event tap running".
- macOS buffer resets: click, any ⌃/⌥/⌘ shortcut, frontmost-app change, plus the
  shared `TypedBuffer.RESET_KEYS`.
