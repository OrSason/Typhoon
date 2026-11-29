"""Build a standalone Typhoon with PyInstaller.

Usage:
    python build.py            # Windows -> dist/Typhoon.exe, macOS -> dist/Typhoon.app
    python build.py --install  # macOS: also copy the app to ~/Applications

Requires the build dependencies:
    pip install -r requirements-build.txt
"""

from __future__ import annotations

import importlib.util
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
IS_MAC = sys.platform == "darwin"
ICON_PATH = ASSETS / ("typhoon.icns" if IS_MAC else "typhoon.ico")
MAC_APP = ROOT / "dist" / "Typhoon.app"
MAC_INSTALL = Path.home() / "Applications" / "Typhoon.app"


def generate_icon() -> None:
    """Render the app icon to a multi-resolution .ico / .icns."""
    from typhoon.icon import make_image

    ASSETS.mkdir(exist_ok=True)
    if IS_MAC:
        make_image(enabled=True, size=1024).save(ICON_PATH, format="ICNS")
    else:
        base = make_image(enabled=True, size=256)
        sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        base.save(ICON_PATH, format="ICO", sizes=sizes)
    print(f"icon -> {ICON_PATH}")


def _pyinstaller_cmd() -> list[str]:
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name", "Typhoon",
        "--icon", str(ICON_PATH),
        "--hidden-import", "PIL._tkinter_finder",
    ]
    if IS_MAC:
        from typhoon.autostart import MAC_LABEL

        cmd += [
            "--onedir",
            "--osx-bundle-identifier", MAC_LABEL,
            "--hidden-import", "pystray._darwin",
        ]
    else:
        cmd += ["--onefile", "--hidden-import", "pystray._win32"]
    return cmd + [str(ROOT / "main.py")]


SIGN_IDENTITY = os.environ.get("TYPHOON_SIGN_IDENTITY", "Typhoon Local Signing")


def _signing_identity() -> str:
    """The named identity if it is in the keychain (see scripts/make-signing-cert.sh), else ad-hoc."""
    out = subprocess.run(
        ["security", "find-identity", "-p", "codesigning"], capture_output=True, text=True
    ).stdout
    return SIGN_IDENTITY if f'"{SIGN_IDENTITY}"' in out else "-"


def _finish_mac_bundle() -> None:
    """Menu-bar only (no Dock icon), real version, then re-sign."""
    from typhoon import __version__

    info = MAC_APP / "Contents" / "Info.plist"
    with info.open("rb") as fh:
        data = plistlib.load(fh)
    data.update(
        {
            "LSUIElement": True,
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "NSHumanReadableCopyright": "Typhoon",
        }
    )
    with info.open("wb") as fh:
        plistlib.dump(data, fh)
    identity = _signing_identity()
    print(f"signing with: {'ad-hoc' if identity == '-' else identity}")
    subprocess.run(
        ["codesign", "--force", "--deep", "--sign", identity, str(MAC_APP)], check=True
    )


def _install_mac() -> None:
    if MAC_INSTALL.exists():
        shutil.rmtree(MAC_INSTALL)
    MAC_INSTALL.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ditto", str(MAC_APP), str(MAC_INSTALL)], check=True)
    print(f"Installed: {MAC_INSTALL}")


def build(argv: list[str]) -> int:
    if importlib.util.find_spec("PyInstaller") is None:
        print(
            "PyInstaller not found. Install build deps first:\n"
            "    pip install -r requirements-build.txt",
            file=sys.stderr,
        )
        return 1

    generate_icon()
    cmd = _pyinstaller_cmd()
    print(" ".join(cmd))
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        return result.returncode
    if IS_MAC:
        _finish_mac_bundle()
        print(f"\nBuilt: {MAC_APP}")
        if "--install" in argv:
            _install_mac()
    else:
        print(f"\nBuilt: {ROOT / 'dist' / 'Typhoon.exe'}")
    return 0


if __name__ == "__main__":
    sys.exit(build(sys.argv[1:]))
