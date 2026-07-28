# Typhoon — repo-specific guidance

Windows-only background tray app that fixes wrong-keyboard-layout text
(Hebrew ⇄ English). Pure Python.

## Commands

- **Setup:** `py -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt`
- **Run:** `python main.py` (lives in the system tray; hotkey rewrites last typed text)
- **Test:** `python tests\test_layout.py` (or `pytest`)
- **Build exe:** `pip install -r requirements-build.txt; python build.py` →
  `dist\Typhoon.exe` (one-file, windowed). `build.py` generates `assets\typhoon.ico`.

## Architecture

- `typhoon/layout.py` — the character maps (`EN_TO_HE` / `HE_TO_EN`) and
  `convert()`. **Pure, unit-tested.** Add new layouts/keys here.
- `typhoon/tracker.py` — `TypedBuffer`, the pure keystroke buffer + reset rules.
- `typhoon/config.py` — reads/writes `config.json` (git-ignored, user-local).
- `typhoon/autostart.py` — run-at-login toggle via the `HKCU\...\Run` registry
  key (per-user, no admin). Path is rewritten on each enable.
- `typhoon/winlang.py` — switches the focused window's input language after a
  fix (`WM_INPUTLANGCHANGEREQUEST`), so the next keystrokes use the right layout.
- `typhoon/icon.py` — `make_image()`, the tray/exe icon drawing (shared by the
  app and `build.py`).
- `typhoon/app.py` — the only module that touches `keyboard`/`pystray`. Keyboard
  hooks feed the buffer; the hotkey triggers in-place replacement.
- `build.py` — PyInstaller one-file build; renders the `.ico` then freezes
  `main.py`.

## Conventions

- Keep keyboard/tray side-effects confined to `app.py`; keep `layout.py` and
  `tracker.py` import-free of hardware libs so they stay testable.
- `config.json` is local-only — never commit it (already in `.gitignore`).
- When editing replacement logic in `app.py`, remember the `_suppress` flag:
  synthetic keystrokes must not feed back into the buffer.

## After a feature merges: rebuild and relaunch the tray

Per the global rule ("Delivering a feature is not done at merge"), a merged PR
does not change what is running. The icon in the system tray is the process that
was started at login, from whatever the code was *then* — it will go on fixing
text the old way indefinitely, and nothing on screen says so.

Once the PR is on `main`:

1. `git checkout main && git pull --ff-only` — rebuild from the updated main,
   never from the working copy.
2. `pip install -r requirements-build.txt; python build.py` → `dist\Typhoon.exe`.
3. **The running tray is the user's app, not yours — don't kill it.** Ask them to
   quit it from the tray menu and relaunch, then confirm the *live* app converts
   with the new behaviour. A rebuilt exe on disk changes nothing while the old
   process is still resident.

If autostart is on, login starts whatever path the `HKCU\...\Run` key holds.
`typhoon/autostart.py` rewrites that path on each enable, so a build that moved
needs the toggle re-applied — otherwise every login quietly resurrects the old
exe and the rebuild looks like it never happened.
