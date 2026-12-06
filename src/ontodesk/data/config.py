"""Connection settings: the graph engine and the data sources.

They hold passwords and keys, so they are kept in the app's private state folder (readable by this user only),
never in the workspace, where a file could be exported or committed. What the page is told about a connection
leaves the secret fields out; it only learns whether one is set."""

from __future__ import annotations

import json
import os
from pathlib import Path
import uuid

from ontodesk.core import store
from ontodesk.core.store import ApiError, lock
from ontodesk.versions.workspace import atomic_write

SECRET_FIELDS = ("password", "passphrase", "private_key")


def _path() -> Path:
    return store.DRAFTS.dir.parent / "connections.json"


def load() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {"engine": data.get("engine") or {}, "sources": data.get("sources") or {}}
    except (OSError, ValueError):
        pass
    return {"engine": {}, "sources": {}}


def save(data: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, json.dumps(data, indent=1).encode("utf-8"))
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def public(conn: dict) -> dict:
    """A connection as the page may see it: secrets replaced by whether they are set."""
    out = {k: v for k, v in conn.items() if k not in SECRET_FIELDS}
    for k in SECRET_FIELDS:
        if conn.get(k):
            out["has_" + k] = True
    return out


def merge(old: dict, new: dict) -> dict:
    """Settings as sent by the page on top of the stored ones: a secret that is left empty keeps its stored value,
    so the form never has to be given (or shown) a password again just to change another field."""
    out = {k: v for k, v in new.items() if not k.startswith("has_")}
    for k in SECRET_FIELDS:
        if not out.get(k) and old.get(k):
            out[k] = old[k]
    return out


def engine_settings() -> dict:
    """The saved engine settings; before anything is saved, a Fuseki server named by the environment (as the
    compose file does), the one that comes with the desktop app, or else the built-in store."""
    saved = load()["engine"]
    if not saved and not os.environ.get("ONTODESK_FUSEKI_URL"):
        from ontodesk.data import bundled
        return {"kind": "bundled"} if bundled.available() else saved     # the desktop app brings its own Fuseki
    if saved:
        return saved
    return {"kind": "fuseki", "url": os.environ["ONTODESK_FUSEKI_URL"], "dataset": os.environ.get("ONTODESK_FUSEKI_DATASET", "ontodesk"),
            "user": os.environ.get("ONTODESK_FUSEKI_USER", "admin"), "password": os.environ.get("ONTODESK_FUSEKI_PASSWORD", "")}


def set_engine(settings: dict) -> dict:
    with lock:
        data = load()
        data["engine"] = merge(data["engine"], settings)
        save(data)
        return data["engine"]


def sources() -> dict:
    return load()["sources"]


def source(sid: str) -> dict:
    found = load()["sources"].get(sid)
    if found is None:
        raise ApiError(404, "no_source", "That data source is not set up on this computer.")
    return {**found, "id": sid}


def put_source(sid: str | None, settings: dict) -> dict:
    with lock:
        data = load()
        sid = sid or uuid.uuid4().hex[:10]
        data["sources"][sid] = merge(data["sources"].get(sid) or {}, {k: v for k, v in settings.items() if k != "id"})
        save(data)
        return {**data["sources"][sid], "id": sid}


def drop_source(sid: str) -> None:
    with lock:
        data = load()
        data["sources"].pop(sid, None)
        save(data)
