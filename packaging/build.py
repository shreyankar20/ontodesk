"""Build the desktop app for the operating system this runs on.

    uv run --extra build python packaging/build.py

The result is in dist/: `OntoDesk.exe` on Windows, `OntoDesk.app` on macOS, and a single
program file on Linux. A build is always for the system it was made on.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent.parent
NAME = "OntoDesk"
ICON = {"win32": "icon.ico", "darwin": "icon.icns"}.get(sys.platform, "icon.png")


def main() -> None:
    web = ROOT / "src" / "ontodesk" / "web"
    args = [
        str(ROOT / "packaging" / "launcher.py"),
        "--name", NAME,
        "--noconfirm", "--clean",
        "--windowed",                                   # no console window behind the app
        "--paths", str(ROOT / "src"),
        "--add-data", f"{web}{os.pathsep}ontodesk/web",      # the page, its styles and scripts
        "--collect-submodules", "ontodesk",
        "--collect-submodules", "uvicorn",
        "--collect-all", "rdflib",
        "--collect-all", "pyshacl",
        "--collect-all", "pyoxigraph",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    if sys.platform != "darwin":
        args.append("--onefile")                        # macOS gets an .app folder instead
    icon = ROOT / "packaging" / ICON
    if icon.exists():
        args += ["--icon", str(icon)]
    PyInstaller.__main__.run(args)


if __name__ == "__main__":
    main()
