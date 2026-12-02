"""Several workspaces: each a named set of working copies with its own history, trash and export locations.

The folder the app is started with is the first workspace ("Default") and stays where it is. Further workspaces
are folders inside it, under `.workspaces/` (folders starting with a dot are not scanned for files, so they do
not show up in the first one). Exactly one workspace is active; which one is remembered between runs."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re

from ontodesk.core import store
from ontodesk.core.store import ApiError, lock
from ontodesk.versions import workspace as wsmod
from ontodesk.versions.tracking import track_file

DIR_NAME = ".workspaces"
DEFAULT = "default"
MAX_NAME = 60


def _dir() -> Path:
    if store.HOME is None:
        raise ApiError(400, "no_workspace", "The app runs without a workspace folder.")
    return store.HOME / DIR_NAME


def _index() -> dict:
    try:
        data = json.loads((_dir() / "index.json").read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"active": DEFAULT, "defaultName": "Default", "items": []}


def _write(idx: dict) -> None:
    _dir().mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(_dir() / "index.json", json.dumps(idx, indent=1, ensure_ascii=False).encode("utf-8"))


def _root(wid: str) -> Path:
    return store.HOME if wid == DEFAULT else _dir() / wid


def _known(idx: dict, wid: str) -> bool:
    return wid == DEFAULT or any(i["id"] == wid for i in idx["items"])


def active_id() -> str:
    """Which workspace the app is working in right now (told from the folder, so it is right even after a restart)."""
    if store.HOME is None or store.WORKSPACE.root is None or store.WORKSPACE.root == store.HOME:
        return DEFAULT
    return store.WORKSPACE.root.name


def _name(idx: dict, wid: str) -> str:
    if wid == DEFAULT:
        return idx.get("defaultName") or "Default"
    return next((i["name"] for i in idx["items"] if i["id"] == wid), wid)


def active() -> dict:
    idx = _index()
    wid = active_id()
    return {"id": wid, "name": _name(idx, wid)}


def listing() -> dict:
    idx = _index()
    now = active_id()
    rows = []
    for wid in [DEFAULT] + [i["id"] for i in idx["items"]]:
        root = _root(wid)
        if not root.is_dir():
            continue
        files = store.WORKSPACE.files() if wid == now else wsmod.Workspace(root).files()
        rows.append({"id": wid, "name": _name(idx, wid), "files": len(files), "active": wid == now, "first": wid == DEFAULT})
    return {"active": now, "workspaces": rows}


def _check_name(idx: dict, name: str, but: str | None = None) -> str:
    name = " ".join((name or "").split())
    if not name:
        raise ApiError(422, "bad_name", "Give the workspace a name.")
    if len(name) > MAX_NAME:
        raise ApiError(422, "bad_name", f"The name can be up to {MAX_NAME} characters.")
    taken = {_name(idx, w).lower() for w in [DEFAULT] + [i["id"] for i in idx["items"]] if w != but}
    if name.lower() in taken:
        raise ApiError(409, "name_taken", f"There is already a workspace called {name}.")
    return name


def switch(wid: str, remember: bool = True) -> dict:
    """Make another workspace the active one. Unsaved edits stay with the workspace that is left."""
    with lock:
        idx = _index()
        if not _known(idx, wid) or not _root(wid).is_dir():
            raise ApiError(404, "no_workspace", "That workspace no longer exists.")
        if wid != active_id():
            store.configure(str(_root(wid)), home=False, **store.SETTINGS)
            for f in store.WORKSPACE.files().values():          # version lists follow the files as they are now
                track_file(f.id, f.name, f.base, f.path)
        if remember and idx.get("active") != wid:
            idx["active"] = wid
            _write(idx)
    return active()


def open_last() -> None:
    """At start: go back to the workspace that was in use when the app was closed."""
    if store.HOME is None:
        return
    wid = _index().get("active") or DEFAULT
    if wid != DEFAULT:
        try:
            switch(wid, remember=False)
        except ApiError:
            pass                                               # its folder is gone: stay in the first workspace


def create(name: str) -> dict:
    with lock:
        idx = _index()
        name = _check_name(idx, name)
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "workspace"
        wid, n = slug, 2
        while wid == DEFAULT or _known(idx, wid) or (_dir() / wid).exists():
            wid, n = f"{slug}-{n}", n + 1
        try:
            (_dir() / wid).mkdir(parents=True)
        except OSError as err:
            raise ApiError(500, "write_failed", f"Could not create the workspace folder: {err}") from err
        idx["items"].append({"id": wid, "name": name})
        _write(idx)
        return switch(wid)


def rename(wid: str, name: str) -> dict:
    with lock:
        idx = _index()
        if not _known(idx, wid):
            raise ApiError(404, "no_workspace", "That workspace no longer exists.")
        name = _check_name(idx, name, but=wid)
        if wid == DEFAULT:
            idx["defaultName"] = name
        else:
            next(i for i in idx["items"] if i["id"] == wid)["name"] = name
        _write(idx)
    return {"id": wid, "name": name}


def delete(wid: str) -> dict:
    """Remove a workspace: its folder is moved to `.workspaces/.trash`, not erased. The first workspace holds the
    others and cannot be removed; clear it instead."""
    with lock:
        idx = _index()
        if wid == DEFAULT:
            raise ApiError(400, "first_workspace", "The first workspace holds the others and can't be deleted. Use Clear… to empty it.")
        if not _known(idx, wid):
            raise ApiError(404, "no_workspace", "That workspace no longer exists.")
        name = _name(idx, wid)
        root = _root(wid)
        if wid == active_id():
            switch(DEFAULT)
            idx = _index()
        if root.is_dir():
            for f in wsmod.Workspace(root).files().values():   # unsaved edits of its files go with it
                store.DRAFTS.drop(f.path)
            trash = _dir() / ".trash"
            try:
                trash.mkdir(parents=True, exist_ok=True)
                os.replace(root, trash / f"{datetime.now():%Y%m%d-%H%M%S}_{wid}")
            except OSError as err:
                raise ApiError(500, "write_failed", f"Could not remove the workspace: {err}") from err
        idx["items"] = [i for i in idx["items"] if i["id"] != wid]
        _write(idx)
    return {"deleted": wid, "name": name, "active": active()}
