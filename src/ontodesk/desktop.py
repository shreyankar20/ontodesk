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


_LOGO = ('<svg width="56" height="56" viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="6" r="2.6" fill="#D99A0B"/><circle cx="19" cy="7" r="2.6" fill="#4C8DF6"/>'
         '<circle cx="12" cy="18" r="2.6" fill="#2BAE8E"/><path d="M7.4 6.4 16.5 7M6.3 8.2l4.4 7.6M17.6 9.3l-4.2 6.6" stroke="currentColor" stroke-width="1.3" fill="none" opacity=".55"/></svg>')
_START_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>OntoDesk</title><style>
:root{color-scheme:light dark; --bg:#F3F4F7; --ink:#151922; --muted:#5C6470; --line:#DDE0E6; --accent:#2F6FDB; --danger:#C0352B}
@media (prefers-color-scheme:dark){:root{--bg:#0C0F14; --ink:#E9ECF1; --muted:#9AA3B0; --line:#252B36; --accent:#6EA2FF; --danger:#F97066}}
html,body{height:100%} body{margin:0; display:grid; place-items:center; background:var(--bg); color:var(--ink); font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; user-select:none; cursor:default}
main{display:flex; flex-direction:column; align-items:center; gap:10px; max-width:520px; padding:24px; text-align:center}
h1{margin:6px 0 0; font-size:26px; letter-spacing:-0.02em} p{margin:0; color:var(--muted)} small{color:var(--muted); font-size:12px}
.bar{width:180px; height:3px; margin:14px 0 6px; border-radius:3px; background:var(--line); overflow:hidden}
.bar i{display:block; width:40%; height:100%; border-radius:3px; background:var(--accent); animation:go 1.2s ease-in-out infinite}
@keyframes go{0%{transform:translateX(-100%)}100%{transform:translateX(250%)}}
@media (prefers-reduced-motion:reduce){.bar i{animation:none; width:100%; opacity:.5}}
.err{color:var(--danger); user-select:text} pre{max-width:100%; margin:6px 0 0; padding:10px 12px; border:1px solid var(--line); border-radius:9px; text-align:left; white-space:pre-wrap; word-break:break-word; font-size:12px; color:var(--muted); user-select:text}
</style></head><body><main>__LOGO__<h1>OntoDesk</h1>__BODY__<small>Version __VERSION__</small></main></body></html>"""


def start_page(failed: str = "") -> str:
    """What the window shows before the app is there: that it is starting, or why it could not."""
    from html import escape

    from ontodesk import __version__
    body = (f'<p class="err">OntoDesk could not start.</p><pre>{escape(failed)}</pre><p>Close the window and start it again. If it stays, report this message.</p>' if failed
            else '<div class="bar" role="progressbar" aria-label="Starting"><i></i></div><p>Starting…</p>')
    return _START_PAGE.replace("__LOGO__", _LOGO).replace("__BODY__", body).replace("__VERSION__", escape(__version__))


def boot(window) -> None:
    """Bring the app up behind the start page, then show it. Runs beside the window, so the window is there at once."""
    try:
        from ontodesk.data import bundled
        from ontodesk.main import start_up

        home = data_dir()
        start_up(home / "workspace", state_dir=str(home / "state"), local_files=True)
        bundled.start(home / "fuseki")               # the included Fuseki, in the background; ready by the time data is loaded
        port = free_port()
        serve(port)
        window.load_url(f"http://127.0.0.1:{port}/")
    except Exception as err:                         # noqa: BLE001  (whatever stops the start is told, instead of a window that stays empty)
        window.load_html(start_page(f"{type(err).__name__}: {err}"))


def clear_download_mark(folder: Path | None = None) -> int:
    """Windows marks every file unpacked from a downloaded zip as "from the internet", and the window library
    (.NET) refuses to load a marked DLL: the app would stop with "Failed to resolve Python.Runtime.Loader.Initialize".
    The mark is taken off the app's own DLLs. Returns how many were cleared; never stops the start."""
    if sys.platform != "win32" and folder is None:
        return 0
    base = folder or (Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else None)
    if base is None or not base.is_dir():
        return 0
    cleared = 0
    for dll in base.rglob("*.dll"):
        try:
            os.remove(f"{dll}:Zone.Identifier")       # the mark is a second stream of the file; gone when there was none
            cleared += 1
        except OSError:
            pass
    return cleared


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "--self-check":
        sys.exit(self_check(sys.argv[2]))
    clear_download_mark()

    import webview

    api = Api()
    api._window = webview.create_window(APP_NAME, html=start_page(), js_api=api, width=1500, height=950, min_size=(1000, 650))
    webview.start(boot, api._window)                 # the window first; the app comes up behind it
    try:
        from ontodesk.data import bundled
        bundled.stop()
    except Exception:                                # noqa: BLE001  (nothing was started that could be stopped)
        pass


if __name__ == "__main__":
    main()
