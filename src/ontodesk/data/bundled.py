"""The Fuseki server that comes with the desktop app.

The installer carries Apache Jena Fuseki and a small Java runtime as one archive. On first use it is unpacked into
the user's application-data folder; the app then starts the server in the background, reachable from this
computer only, and stops it again when the app closes. Its data lives in the same folder and stays across
updates. Where there is no such archive (Docker, a run from source), none of this applies."""

from __future__ import annotations

import atexit
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request

VERSION = "5.1.0"                                # of Fuseki; also names the folder the archive is unpacked into
DATASET = "ontodesk"
ARCHIVE = "fuseki-runtime.tar.gz"
START_WAIT_S = 90

_lock = threading.Lock()
_unpack_lock = threading.Lock()
_state = {"state": "absent", "error": "", "url": "", "home": None, "process": None}
_ready = threading.Event()


def archive() -> Path | None:
    """The archive inside the installed app, or the one named by ONTODESK_FUSEKI_RUNTIME (for trying it from source)."""
    named = os.environ.get("ONTODESK_FUSEKI_RUNTIME")
    for p in ([Path(named)] if named else []) + [Path(getattr(sys, "_MEIPASS", "")) / "ontodesk" / "bundled" / ARCHIVE]:
        if p.is_file():
            return p
    return None


def runtime() -> Path | None:
    """The unpacked files that come with the desktop app (Java, Fuseki, the reasoner); None where there are none."""
    if _state["home"] is None or archive() is None:
        return None
    with _unpack_lock:
        return _unpack(Path(_state["home"]))


def available() -> bool:
    return _state["home"] is not None and archive() is not None


def status() -> dict:
    return {"state": _state["state"], "error": _state["error"]}


def _answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/$/ping", timeout=2) as res:
            return res.status == 200
    except OSError:
        return False


def _unpack(home: Path) -> Path:
    """The server's files, unpacked once per version."""
    # named after the archive itself: a newer app brings a different archive (another Fuseki, the reasoner added)
    # and must not go on using the files an older one unpacked
    target = home / f"runtime-{VERSION}-{archive().stat().st_size}"
    if (target / ".complete").is_file():
        return target
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    with tarfile.open(archive()) as tar:
        tar.extractall(target, filter="tar")     # our own archive; the runtime needs its links and executable files as they are
    (target / ".complete").write_text(VERSION)
    for old in home.glob("runtime-*"):           # an earlier version's files are no longer needed
        if old != target:
            shutil.rmtree(old, ignore_errors=True)
    return target


def _run(home: Path) -> None:
    try:
        home.mkdir(parents=True, exist_ok=True)
        note = home / "server.json"
        try:                                     # a server left running by an app that was closed abruptly is used again:
            left = json.loads(note.read_text())  # two servers cannot open the same data
            if _answers(left["url"]):
                _state.update(state="running", url=left["url"])
                return
        except (OSError, ValueError, KeyError):
            pass
        with _unpack_lock:
            runtime = _unpack(home)
        java = runtime / "jre" / "bin" / ("java.exe" if sys.platform == "win32" else "java")
        base = home / "base"
        (base / "db").mkdir(parents=True, exist_ok=True)
        (base / "configuration").mkdir(exist_ok=True)   # the dataset, described once for Docker and for here
        settings = (Path(__file__).parent / "assets" / "fuseki-dataset.ttl").read_text(encoding="utf-8")
        (base / "configuration" / f"{DATASET}.ttl").write_text(settings.replace("@LOCATION@", (base / "db").as_posix()), encoding="utf-8")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        log = open(home / "fuseki.log", "ab")    # noqa: SIM115  (stays open for as long as the server writes to it)
        process = subprocess.Popen(
            [str(java), "-jar", str(runtime / "fuseki-server.jar"), "--localhost", f"--port={port}"],
            cwd=str(runtime), env={**os.environ, "FUSEKI_HOME": str(runtime), "FUSEKI_BASE": str(base)}, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _state["process"] = process
        deadline = time.monotonic() + START_WAIT_S
        while time.monotonic() < deadline:
            if _answers(url):
                note.write_text(json.dumps({"url": url, "pid": process.pid}))
                _state.update(state="running", url=url)
                return
            if process.poll() is not None:
                raise RuntimeError(f"it stopped right away (see {home / 'fuseki.log'})")
            time.sleep(0.3)
        raise RuntimeError(f"it did not answer within {START_WAIT_S} seconds (see {home / 'fuseki.log'})")
    except Exception as err:                     # whatever goes wrong, the app itself keeps working with its own store
        stop()
        _state.update(state="failed", error=str(err))
    finally:
        _ready.set()


def start(home: Path) -> None:
    """Start the server in the background. `home` is where its files and its data are kept."""
    with _lock:
        _state["home"] = Path(home)
        if archive() is None or _state["state"] in ("starting", "running"):
            return
        _state.update(state="starting", error="")
        _ready.clear()
        threading.Thread(target=_run, args=(Path(home),), daemon=True, name="ontodesk-fuseki").start()
    atexit.register(stop)


def url(wait_s: float = START_WAIT_S + 5) -> str | None:
    """The server's address once it runs; None when it could not be started."""
    if _state["state"] == "starting":
        _ready.wait(wait_s)
    return _state["url"] if _state["state"] == "running" else None


def stop() -> None:
    process = _state.get("process")
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
    _state["process"] = None
    if _state["state"] == "running":
        _state.update(state="absent", url="")
    home = _state.get("home")
    if home and process is not None:
        (Path(home) / "server.json").unlink(missing_ok=True)
