"""Build the desktop app for the operating system this runs on.

    python packaging/fetch_fuseki.py
    uv run --extra build --extra data --extra snowflake --extra databricks python packaging/build.py

The first step fetches Apache Jena Fuseki and makes the small Java runtime it needs; both go into the app, so
the desktop app can do everything the Docker setup can.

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
        "--add-data", f"{ROOT / 'src' / 'ontodesk' / 'data' / 'assets'}{os.pathsep}ontodesk/data/assets",
        "--collect-submodules", "ontodesk",
        "--collect-submodules", "uvicorn",
        "--collect-all", "rdflib",
        "--collect-all", "pyshacl",
        "--collect-all", "pyoxigraph",
        # data sources: loaded by name when a source of that kind is used, so they are named here
        "--hidden-import", "psycopg", "--collect-all", "psycopg", "--collect-all", "psycopg_binary",
        "--hidden-import", "openpyxl", "--collect-all", "openpyxl",
        "--hidden-import", "snowflake.connector", "--collect-all", "snowflake",
        "--hidden-import", "oracledb", "--collect-all", "oracledb",
        "--hidden-import", "databricks.sql", "--collect-all", "databricks", "--collect-submodules", "thrift",
        "--collect-all", "certifi", "--collect-submodules", "cryptography",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    runtime = ROOT / "build" / "fuseki-runtime.tar.gz"        # made by packaging/fetch_fuseki.py
    if not runtime.is_file():
        sys.exit("build/fuseki-runtime.tar.gz is missing. Run first:  python packaging/fetch_fuseki.py")
    args += ["--add-data", f"{runtime}{os.pathsep}ontodesk/bundled"]
    if sys.platform != "darwin":
        args.append("--onefile")                        # macOS gets an .app folder instead
    icon = ROOT / "packaging" / ICON
    if icon.exists():
        args += ["--icon", str(icon)]
    PyInstaller.__main__.run(args)


if __name__ == "__main__":
    main()
