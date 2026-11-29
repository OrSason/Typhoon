"""Run-at-login support.

Windows: the per-user ``HKCU\\...\\Run`` registry key.
macOS: a per-user LaunchAgent in ``~/Library/LaunchAgents``.

Neither needs admin rights. The command is (re)written from the *current* app
or script path each time autostart is enabled, so it stays correct if you move
the project or rebuild.
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

_VALUE_NAME = "Typhoon"
MAC_LABEL = "io.github.orsason.typhoon"
MAC_PLIST = Path.home() / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"
MAC_LOG = Path.home() / "Library" / "Logs" / "Typhoon.log"
_MAIN_PY = Path(__file__).resolve().parent.parent / "main.py"


def mac_app_bundle(executable: str | None = None) -> Path | None:
    """The enclosing ``Foo.app`` of a frozen executable, if any."""
    exe = Path(executable or sys.executable).resolve()
    for parent in exe.parents:
        if parent.suffix == ".app":
            return parent
    return None


def mac_program_args() -> list[str]:
    bundle = mac_app_bundle() if getattr(sys, "frozen", False) else None
    if bundle is not None:
        return ["/usr/bin/open", "-a", str(bundle)]
    return [sys.executable, str(_MAIN_PY)]


def mac_plist(program_args: list[str]) -> dict:
    return {
        "Label": MAC_LABEL,
        "ProgramArguments": program_args,
        "RunAtLoad": True,
        "ProcessType": "Interactive",
        "StandardOutPath": str(MAC_LOG),
        "StandardErrorPath": str(MAC_LOG),
    }


def _mac_is_enabled() -> bool:
    return MAC_PLIST.exists()


def _mac_enable(app: str | None = None) -> None:
    args = ["/usr/bin/open", "-a", str(Path(app).resolve())] if app else mac_program_args()
    MAC_PLIST.parent.mkdir(parents=True, exist_ok=True)
    MAC_LOG.parent.mkdir(parents=True, exist_ok=True)
    with MAC_PLIST.open("wb") as fh:
        plistlib.dump(mac_plist(args), fh)


def _mac_disable() -> None:
    subprocess.run(
        ["launchctl", "bootout", f"gui/{os.getuid()}/{MAC_LABEL}"],
        capture_output=True,
        check=False,
    )
    MAC_PLIST.unlink(missing_ok=True)


_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _win_launch_command() -> str:
    """The command Windows should run at login to start Typhoon."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe_dir = Path(sys.executable).parent
    pythonw = exe_dir / "pythonw.exe"
    runner = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{runner}" "{_MAIN_PY}"'


def _win_is_enabled() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, _VALUE_NAME)
            return bool(value)
    except FileNotFoundError:
        return False


def _win_enable() -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
        winreg.SetValueEx(key, _VALUE_NAME, 0, winreg.REG_SZ, _win_launch_command())


def _win_disable() -> None:
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, _VALUE_NAME)
    except FileNotFoundError:
        pass


if sys.platform == "darwin":
    is_enabled, enable, disable = _mac_is_enabled, _mac_enable, _mac_disable
else:
    is_enabled, enable, disable = _win_is_enabled, _win_enable, _win_disable


def toggle() -> bool:
    """Flip autostart and return the new state."""
    if is_enabled():
        disable()
        return False
    enable()
    return True


def main(argv: list[str]) -> int:
    """``python -m typhoon.autostart on [--app PATH.app]|off|status``."""
    cmd = argv[0] if argv else "status"
    if cmd == "on" and "--app" in argv and sys.platform == "darwin":
        _mac_enable(argv[argv.index("--app") + 1])
    elif cmd == "on":
        enable()
    elif cmd == "off":
        disable()
    elif cmd != "status":
        print("usage: python -m typhoon.autostart on [--app PATH]|off|status", file=sys.stderr)
        return 2
    print("autostart:", "on" if is_enabled() else "off")
    if sys.platform == "darwin" and is_enabled():
        print(MAC_PLIST)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
