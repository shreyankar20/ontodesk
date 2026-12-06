"""The desktop app: the same application in its own window, with the computer's own Open and Save dialogs.

The server runs inside this program on a free port that only this computer can reach. The window shows the
page; when the page needs a file, it asks this program, which opens the system dialog and hands back the path.
"""

from __future__ import annotations

import os
from pathlib import Path
import socket
import sys
import threading
import time

APP_NAME = "OntoDesk"
FILE_TYPES = ("Turtle files (*.ttl;*.turtle;*.n3;*.nt)", "All files (*.*)")


def data_dir() -> Path:
    """Where the app keeps its workspace and unsaved drafts: the user's own application-data folder."""
    if os.environ.get("ONTODESK_DATA_DIR"):
        return Path(os.environ["ONTODESK_DATA_DIR"])
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "ontodesk"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Api:
    """What the page can ask the desktop program for (reachable in the page as window.pywebview.api)."""

    def __init__(self) -> None:
        self._window = None          # underscore: not offered to the page
        self._last_dir = ""

    def pick_path(self, save: bool = False, name: str = "") -> str | None:
        """Show the system's Open (or Save) dialog and return the chosen file's full path, or None."""
        import webview

        kinds = getattr(webview, "FileDialog", None)
        kind = (kinds.SAVE if save else kinds.OPEN) if kinds else (webview.SAVE_DIALOG if save else webview.OPEN_DIALOG)
        picked = self._window.create_file_dialog(kind, directory=self._last_dir, save_filename=name or "", file_types=FILE_TYPES)
        if not picked:
            return None
        path = picked if isinstance(picked, str) else picked[0]
        self._last_dir = str(Path(path).parent)
        return path

    def pick_folder(self) -> str | None:
        """Show the system's Choose Folder dialog and return the chosen folder's full path, or None."""
        import webview

        kinds = getattr(webview, "FileDialog", None)
        picked = self._window.create_file_dialog(kinds.FOLDER if kinds else webview.FOLDER_DIALOG, directory=self._last_dir)
        if not picked:
            return None
        path = picked if isinstance(picked, str) else picked[0]
        self._last_dir = path
        return path


def serve(port: int) -> threading.Thread:
    """Start the application's server in the background and wait until it answers."""
    import uvicorn

    from ontodesk.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True, name="ontodesk-server")
    thread.start()
    for _ in range(200):
        if server.started:
            return thread
        if not thread.is_alive():
            break
        time.sleep(0.05)
    raise RuntimeError("The application could not start its server.")


def self_check(report: str) -> int:
    """Try the parts that cannot be seen from outside a packaged app: the database drivers and the included
    Fuseki. Writes what it found to `report` and returns 0 when all of it works. Opens no window."""
    import json
    import tempfile

    from ontodesk.data import bundled
    from ontodesk.data.engine import HttpEngine

    found: dict = {}
    for name, module in (("postgres", "psycopg"), ("snowflake", "snowflake.connector"), ("excel", "openpyxl"), ("oracle", "oracledb"), ("databricks", "databricks.sql"), ("snowflake keys", "cryptography.hazmat.primitives.serialization")):
        try:
            __import__(module, fromlist=["x"])
            found[name] = "ok"
        except Exception as err:                         # whatever keeps a driver from loading is what the report is for
            found[name] = f"FAILED: {type(err).__name__}: {err}"
    try:                                                 # reading a document for terms: the PDF reader, and the grammar of both languages on a sentence each
        import pdfplumber                                # noqa: F401
        import pypdf                                     # noqa: F401

        from ontodesk.core import termscan
        block = lambda text: {"kind": "text", "text": text, "level": None, "page": 1, "section": "", "strong": []}        # noqa: E731
        got = termscan.scan([block("A hold request is a request by a member to reserve an item that is on loan. The hold request lapses after a week."),
                             block("Unter einer Fernleihe versteht man die Ausleihe eines Mediums aus einer anderen Bibliothek im Auftrag eines Mitglieds.")])["terms"]
        names = {t["name"].lower() for t in got if t["definition"]}
        found["documents"] = "ok" if {"hold request", "fernleihe"} <= names else f"FAILED: defined terms found were {sorted(names)}"
    except Exception as err:
        found["documents"] = f"FAILED: {type(err).__name__}: {err}"
    try:                                                 # text in a picture: a few words are drawn and read back, with the Latin-script model
        from PIL import Image, ImageDraw, ImageFont

        from ontodesk.core import ocr
        img = Image.new("RGB", (900, 140), "white")
        ImageDraw.Draw(img).text((30, 40), "Fernleihe der Mitglieder", fill="black", font=ImageFont.load_default(size=44))
        got = " ".join(b["text"] for b in ocr.read(img))
        found["text recognition"] = "ok" if ocr.used_latin() and "Fernleihe" in got and "Mitglieder" in got else f"FAILED: read {got!r}" + ("" if ocr.used_latin() else " (the Latin-script model is not in this build)")
    except Exception as err:
        found["text recognition"] = f"FAILED: {type(err).__name__}: {err}"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        if bundled.archive() is None:
            found["fuseki"] = "FAILED: not included in this build"
        else:
            bundled.start(Path(tmp) / "fuseki")
            address = bundled.url()
            try:
                if not address:
                    raise RuntimeError(bundled.status()["error"])
                engine = HttpEngine(address, bundled.DATASET)
                engine.put_graph("urn:ontodesk:check", b"<urn:a> <urn:b> <urn:c> .\n")
                n = engine.select("SELECT (COUNT(*) AS ?n) WHERE { GRAPH <urn:ontodesk:check> { ?s ?p ?o } }")["rows"][0][0]["value"]
                found["fuseki"] = "ok" if n == "1" else f"FAILED: read back {n} statements instead of 1"
                shape = b"@prefix sh: <http://www.w3.org/ns/shacl#> . <urn:s> a sh:NodeShape ; sh:targetClass <urn:none> ."
                found["fuseki shacl"] = "ok" if engine.shacl(shape) else "FAILED: the SHACL service is not there"
            except Exception as err:
                found["fuseki"] = f"FAILED: {err}"
            try:                                     # the reasoner, on an ontology with one thing to infer
                from rdflib import Graph

                from ontodesk.core import reasoner

                class Tiny:
                    graph = Graph().parse(format="turtle", data="@prefix : <urn:t:> . @prefix owl: <http://www.w3.org/2002/07/owl#> . @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> . "
                                          ":A a owl:Class . :p a owl:ObjectProperty . :C a owl:Class ; owl:equivalentClass [ a owl:Class ; owl:intersectionOf ( :A [ a owl:Restriction ; owl:onProperty :p ; owl:someValuesFrom :A ] ) ] . "
                                          ":D a owl:Class ; rdfs:subClassOf :A , [ a owl:Restriction ; owl:onProperty :p ; owl:someValuesFrom :A ] .")

                    @staticmethod
                    def display(iri):
                        return iri

                got = reasoner.run(Tiny, "hermit")
                found["reasoner"] = "ok" if ["urn:t:D", "urn:t:C"] in got["subclasses"] else f"FAILED: inferred {got['subclasses']}"
            except Exception as err:
                found["reasoner"] = f"FAILED: {getattr(err, 'detail', err)}"
            finally:
                bundled.stop()
    Path(report).write_text(json.dumps(found, indent=1), encoding="utf-8")
    return 0 if all(v == "ok" for v in found.values()) else 1


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "--self-check":
        sys.exit(self_check(sys.argv[2]))

    import webview

    from ontodesk.data import bundled
    from ontodesk.main import start_up

    home = data_dir()
    start_up(home / "workspace", state_dir=str(home / "state"), local_files=True)
    bundled.start(home / "fuseki")                   # the included Fuseki, in the background; ready by the time data is loaded
    port = free_port()
    serve(port)
    api = Api()
    api._window = webview.create_window(APP_NAME, f"http://127.0.0.1:{port}/", js_api=api, width=1500, height=950, min_size=(1000, 650))
    webview.start()
    bundled.stop()


if __name__ == "__main__":
    main()
