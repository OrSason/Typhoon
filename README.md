# Typhoon ⌨️🌀

A tiny **Windows and macOS background app** that fixes text you typed in the **wrong
keyboard layout**. You meant to write English but the keyboard was set to Hebrew,
so `hello` came out as `יקךךם`. Press a hotkey and Typhoon rewrites the last thing
you typed into the correct layout — in place, in whatever app you're using.

It works both ways (Hebrew ⇄ English) and auto-detects the direction.

> **On a Mac?** Jump to [macOS](#macos). The rest of this page up to there is
> the Windows setup.

## How it works

Typhoon lives in your system tray and quietly keeps a buffer of the last segment
you typed. When you press the hotkey it:

1. Reads the buffered text (e.g. `יקךךם`).
2. Re-maps each character to the key on the *other* layout (`hello`).
3. Deletes the original with backspaces and types the corrected version.

The buffer is cleared whenever you press Enter/Tab/Esc or move the caret with the
arrow keys, so it only ever rewrites your current word/phrase.

## Setup

```powershell
# from the project root
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run

```powershell
python main.py
```

A cyan **T** icon appears in the tray. Type some gibberish, then press the hotkey.

> **Note:** the `keyboard` library installs a low-level Windows hook. If the
> hotkey or replacement doesn't work, run the terminal **as Administrator** —
> elevated apps (and some games) ignore input from non-elevated processes.

### Default hotkey

`Ctrl + Alt + Win` — rewrite the last typed segment.

### Changing the hotkey

Right-click the tray icon → **Change hotkey (…)**, then press the new combo. It's
saved to `config.json` and rebound immediately — no restart. (You can also edit
the `hotkey` value in `config.json` directly.)

> The default is modifier-only (Ctrl+Alt+Win), which Typhoon deliberately does
> **not** suppress — suppressing bare modifiers would break them system-wide.
> Combos that include a normal key (e.g. `ctrl+alt+space`) *are* suppressed so
> the key isn't typed into your document.

## Build a standalone .exe

No Python needed on the target machine — produce a single self-contained exe:

```powershell
pip install -r requirements-build.txt
python build.py
```

Output: **`dist\Typhoon.exe`** (~16 MB, one file, no console window). Double-click
it to run; it appears in the tray just like `python main.py`. The build also
generates `assets\typhoon.ico` for the exe icon.

> If the hotkey needs admin rights (see note above), right-click `Typhoon.exe`
> → **Run as administrator**, or set that permanently via the exe's
> Properties → Compatibility tab.

## Configuration

A `config.json` is created/read at the project root when you run from source
(it's git-ignored — it's your local preference). The built `Typhoon.exe` keeps
its own in `%APPDATA%\Typhoon\config.json`, so settings survive restarts and
rebuilds. Defaults:

```json
{
  "hotkey": "ctrl+alt+windows",
  "enabled": true,
  "send_delay": 0.005,
  "switch_language": true,
  "monitor_hotkey": "ctrl+alt+m"
}
```

- **hotkey** — any combo the [`keyboard`](https://github.com/boppreh/keyboard)
  library understands, e.g. `"ctrl+alt+q"` or `"pause"`.
- **send_delay** — pause between synthetic keystrokes. Increase it (e.g. `0.02`)
  if replacements come out garbled in a slow app.
- **switch_language** — after fixing text, also switch the focused window's
  input language to match (Hebrew gibberish → English keyboard, and vice-versa)
  so your *next* keystrokes are already in the right layout. Set `false` to
  leave the input language untouched.

You can also toggle Typhoon on/off, **Start with Windows**, or quit from the tray
icon's right-click menu.

## Start with Windows

Right-click the tray icon → **Start with Windows** to launch Typhoon
automatically at login. This writes a per-user entry under
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (no admin needed) pointing
at the current exe (or `pythonw main.py` when running from source). Toggle it off
the same way. The path is refreshed every time you enable it, so it survives
moving the project or rebuilding the exe.

## macOS

Typhoon runs as a **menu-bar app** (cyan **T**, no Dock icon).

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

### Permission: Accessibility

macOS only lets an app watch and type keystrokes once you allow it under
**System Settings → Privacy & Security → Accessibility**. Turn on **Typhoon**
(the built app) or, when running from source, the terminal app you started it
from. Until then the menu shows **⚠ Grant Accessibility access…**. Typhoon
retries every 3 seconds, so no restart is needed after you allow it.

### Hotkey

Default: **`⌃⌥⌘` (Control + Option + Command)**. Press all three, then let go:
the fix happens on release, so held modifiers never leak into the typed text.
Pressing any other key while holding them cancels it. Change it from the menu
(**Change hotkey…**, then press the new combination; Esc cancels). Combinations
that include a normal key, e.g. `ctrl+alt+space`, fire on key-down and swallow
the key. Besides Enter/Tab/Esc/arrows, the buffer also resets on a click, on any
⌃/⌥/⌘ shortcut (⌘V, ⌘Z, ⌘Tab, ⌘N…) and when the frontmost app changes, because
each of those changes what is under the caret.

### Build the app

```bash
.venv/bin/pip install -r requirements-build.txt
.venv/bin/python build.py --install
```

Output: `dist/Typhoon.app`, copied to `~/Applications/Typhoon.app` with
`--install`.

**Sign it with a stable identity, once per Mac**, so the Accessibility grant
survives rebuilds:

```bash
scripts/make-signing-cert.sh
```

This creates a self-signed code-signing certificate, "Typhoon Local Signing",
in your login keychain, and `build.py` uses it automatically
(`TYPHOON_SIGN_IDENTITY` overrides the name). Without it the build is ad-hoc
signed, and macOS treats **every rebuild as a new app**. Toggling or re-adding it
in the Accessibility list does not help then. Clear the old entry with
`tccutil reset Accessibility io.github.orsason.typhoon`, relaunch, and allow
it again.

### Start at login

Menu → **Start at login**, or from a terminal:

```bash
.venv/bin/python -m typhoon.autostart on --app ~/Applications/Typhoon.app
```

This writes `~/Library/LaunchAgents/io.github.orsason.typhoon.plist`, which
runs `open -a <app>` at login. `off` removes it and `status` shows it. Logs go
to `~/Library/Logs/Typhoon.log`. The config lives in
`~/Library/Application Support/Typhoon/config.json` (same keys as above).

## Switch a shared monitor between two computers

If two computers share one monitor, **Ctrl+Alt+M** (⌃⌥M on macOS) hands the
monitor to the other one. The same action is in the tray / menu-bar menu as
**Switch monitor to other computer**.

It works by turning off *this* computer's display signal; the monitor then
scans its inputs and lands on the one that still has a picture. That makes it
work on monitors that ignore direct input-select (DDC/CI) commands, but it has
limits:

- The switch takes a few seconds — that is the monitor scanning, not Typhoon.
- The other computer must be awake and sending a picture.
- Don't touch this computer's mouse or keyboard until the other one appears;
  any input wakes the display and cancels the switch.
- It needs a monitor that auto-switches to an active input when its current
  one goes dark.

Change the combo with `"monitor_hotkey"` in `config.json`; set it to `""` to
turn the hotkey off (the menu item stays).

### macOS with more than one display

By default the switch sleeps **every** display on the Mac. To hand over only
the shared monitor, set its name (as shown in System Settings > Displays) in
`config.json`:

```json
"monitor_display": "Redmi 30 HFCW"
```

Then ⌃⌥M turns off only that display's signal; the other screens stay on, and
mouse or keyboard input does not undo it. After `"monitor_return_after"`
seconds (default `10`) the Mac turns the display back on by itself. The
monitor stays on the other computer, which still has a picture, so the switch
hotkey on the other computer alone brings it back to the Mac. Set it to `0` to
keep the display off until you press ⌃⌥M again (menu: **Take monitor back**).

macOS keeps a display turned off even after Typhoon exits, so Typhoon turns it
back on when you quit it and again the next time it starts.

### Windows: coming back is ready for the next switch

On Windows the switch still turns off every monitor on that PC. After
`"monitor_return_after"` seconds (default `10`) Typhoon wakes the Windows
display again while the monitor shows the other computer, so the next switch
from the Mac finds a picture here. Results go to `typhoon.log` next to
`config.json` (`%APPDATA%\Typhoon` for the built exe).

### Move a Logitech keyboard and mouse too

Logitech Easy-Switch devices connected over Bluetooth (MX Keys, MX Master
and similar) can follow the monitor. Set the **other** computer's Easy-Switch
channel in each computer's `config.json`:

```json
"logi_switch_to": 3
```

e.g. `3` on the Mac (Windows is channel 3) and `1` on Windows (the Mac is
channel 1). The monitor switch then also sends the keyboard and mouse to that
channel, the same as pressing their Easy-Switch buttons. On macOS, allow
Typhoon under System Settings > Privacy & Security > **Input Monitoring**;
without it the mouse switches but the keyboard cannot be reached. Devices on
a Logi Bolt or Unifying receiver are not handled.

**Karabiner-Elements** takes exclusive hold of every keyboard it remaps, which
blocks the switch command. Typhoon marks the Logitech keyboard as ignored in
`~/.config/karabiner/karabiner.json` for the second it needs, sends the
switch, then writes the file back exactly as it was. If Typhoon dies in
between, it puts the file back the next time it starts.

To move only the keyboard and mouse and leave the monitor where it is, press
**Ctrl+Alt+N** (⌃⌥N on macOS), or use **Switch keyboard and mouse only** in the
tray menu. Change the combo with `"logi_hotkey"`; `""` turns it off.

## Tests

The layout conversion is pure logic and has no hardware dependency:

```powershell
python tests\test_layout.py
# or, if you have pytest:
pytest
```

## Project layout

```
main.py              # entry point
typhoon/
  layout.py          # Hebrew<->English key maps + convert()
  tracker.py         # in-memory "what did I just type" buffer
  config.py          # config.json load/save
  monitor.py         # shared-monitor switch (cuts the display signal)
  autostart.py       # run at login (Windows Run key / macOS LaunchAgent)
  app.py             # Windows: keyboard hooks, global hotkey, tray icon
  mac_app.py         # macOS: hotkey + menu-bar app
  mac_input.py       # macOS: Quartz event tap + synthetic typing
  mac_keys.py        # macOS: keycodes and hotkey parsing (pure)
  mac_lang.py        # macOS: input-source switching
tests/
  test_layout.py
  test_version.py
```

## Version

Check the installed version without launching the tray app:

```powershell
python main.py --version    # e.g. "Typhoon 0.2.0"
```

The same version shows in the tray-icon tooltip and at the top of its
right-click menu. Versioning follows [SemVer](https://semver.org/) — see
[`docs/VERSIONING.md`](docs/VERSIONING.md) and [`CHANGELOG.md`](CHANGELOG.md).

## Caveats

- The buffer mirrors your keystrokes; it can't see text you select with the
  mouse or paste. Typhoon rewrites what *it* recorded since the last reset.
- Windows uses the Win32 keyboard hook via `keyboard`. macOS uses a Quartz event
  tap, which receives nothing while a password field (secure input) has focus.
