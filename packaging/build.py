"""Build the desktop app for the operating system this runs on.

    python packaging/fetch_fuseki.py
    python packaging/fetch_ocr.py
    uv run --extra build --extra data --extra snowflake --extra databricks python packaging/build.py

The first step fetches Apache Jena Fuseki and makes the small Java runtime it needs; both go into the app, so
the desktop app can do everything the Docker setup can.

The result is in dist/: the folder `OntoDesk` with the program in it (`OntoDesk.exe` on Windows, `OntoDesk` on
Linux), and `OntoDesk.app` on macOS. A build is always for the system it was made on.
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
        # reading documents for terms: PDF text and layout, grammar (spaCy and its two language models, loaded by name), word frequencies
        "--collect-all", "pypdf", "--collect-all", "pdfplumber", "--collect-all", "pdfminer", "--collect-all", "pypdfium2",
        "--collect-all", "spacy", "--collect-all", "thinc", "--collect-all", "srsly", "--collect-all", "blis", "--collect-all", "cymem", "--collect-all", "preshed",
        "--collect-all", "murmurhash", "--collect-all", "wasabi", "--collect-all", "catalogue", "--collect-all", "confection", "--collect-all", "spacy_legacy", "--collect-all", "spacy_loggers",
        "--hidden-import", "en_core_web_md", "--collect-all", "en_core_web_md", "--hidden-import", "de_core_news_md", "--collect-all", "de_core_news_md",
        "--collect-all", "wordfreq", "--collect-all", "langcodes", "--collect-all", "ftfy",
        # text in pictures: RapidOCR with onnxruntime and opencv; its Latin-script model comes with ontodesk/data/assets (packaging/fetch_ocr.py)
        "--collect-all", "rapidocr_onnxruntime", "--collect-all", "onnxruntime", "--collect-all", "cv2", "--collect-all", "shapely", "--hidden-import", "pyclipper", "--hidden-import", "yaml",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    runtime = ROOT / "build" / "fuseki-runtime.tar.gz"        # made by packaging/fetch_fuseki.py
    if not runtime.is_file():
        sys.exit("build/fuseki-runtime.tar.gz is missing. Run first:  python packaging/fetch_fuseki.py")
    if not (ROOT / "src" / "ontodesk" / "data" / "assets" / "ocr" / "latin_PP-OCRv5_rec_mobile.onnx").is_file():
        sys.exit("The text recognition model is missing. Run first:  python packaging/fetch_ocr.py")
    args += ["--add-data", f"{runtime}{os.pathsep}ontodesk/bundled"]
    # Every system gets a folder (dist/OntoDesk/ with the program in it; an .app folder on macOS): nothing is unpacked at
    # each start. One file would unpack over a gigabyte every time, which a virus scanner can stretch to many minutes.
    icon = ROOT / "packaging" / ICON
    if icon.exists():
        args += ["--icon", str(icon)]
    PyInstaller.__main__.run(args)


if __name__ == "__main__":
    main()
