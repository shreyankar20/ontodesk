"""Endpoints for files on the user's own machine: browse folders, open a file from where it lives, and set
where a workspace file is exported to. Only available when the app was started with local files allowed."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import string

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from ontodesk.core import store
from ontodesk.core.store import ApiError, lock, MAX_UPLOAD_BYTES, write_guard
from ontodesk.versions.sync import origin_of, set_origin, sync_mark, target_key
from ontodesk.versions.tracking import store_in_workspace, workspace_file

router = APIRouter()
SUFFIXES = (".ttl", ".turtle", ".n3", ".nt")
_last_dir: list[Path] = []          # where the user browsed last, so the next dialog starts there


def _guard(request: Request) -> None:
    write_guard(request)
    if not store.LOCAL_FILES:
        raise ApiError(403, "no_local_files", "This app was not started with access to files on this machine.")
    if store.WORKSPACE.root is None:
        raise ApiError(409, "no_workspace", "The app has no workspace folder.")


def _path(text: str) -> Path:
    try:
        p = Path(text).expanduser()
        if not p.is_absolute():
            raise ValueError
        return p.resolve()
    except (OSError, ValueError, RuntimeError):
        raise ApiError(400, "bad_path", "That is not a full path on this machine.") from None


def _turtle(p: Path) -> None:
    if p.suffix.lower() not in SUFFIXES:
        raise ApiError(400, "bad_file", "Only Turtle files can be opened (" + ", ".join(SUFFIXES) + ").")


@router.get("/api/local/browse")
def browse(request: Request, dir: str | None = Query(None, description="Folder to list; default: where you were last, or your home folder")) -> dict:
    """The folders and Turtle files in a folder, for the app's own file dialog."""
    _guard(request)
    here = _path(dir) if dir else (_last_dir[0] if _last_dir and _last_dir[0].is_dir() else Path.home())
    if not here.is_dir():
        raise ApiError(404, "not_found", f"{here} is not a folder.")
    dirs, files = [], []
    try:
        for entry in os.scandir(here):
            try:
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    dirs.append(entry.name)
                elif entry.is_file() and entry.name.lower().endswith(SUFFIXES):
                    files.append({"name": entry.name, "size": entry.stat().st_size})
            except OSError:
                continue
    except OSError as err:
        raise ApiError(403, "unreadable", f"{here} cannot be read: {err.strerror or err}") from err
    _last_dir[:] = [here]
    drives = [f"{c}:\\" for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")] if os.name == "nt" else []
    return {"dir": str(here), "parent": str(here.parent) if here.parent != here else None, "home": str(Path.home()), "drives": drives,
            "dirs": sorted(dirs, key=str.lower), "files": sorted(files, key=lambda f: f["name"].lower()), "sep": os.sep}


class PathRequest(BaseModel):
    path: str


@router.post("/api/local/open", status_code=201)
def open_local(req: PathRequest, request: Request) -> dict:
    """Open a file from where it lives. A working copy goes into the workspace, and the app remembers the
    file it came from: Update reads that file again, Export writes back to it."""
    _guard(request)
    src = _path(req.path)
    _turtle(src)
    if not src.is_file():
        raise ApiError(404, "not_found", f"{src} was not found.")
    try:
        if src.stat().st_size > MAX_UPLOAD_BYTES:
            raise ApiError(413, "too_large", f"{src.name} is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
        data = src.read_bytes()
    except OSError as err:
        raise ApiError(403, "unreadable", f"{src} cannot be read: {err.strerror or err}") from err
    with lock:
        # a file of this name that came from somewhere else keeps its place: this one gets its folder in the name
        name = src.name
        for f in store.WORKSPACE.files().values():
            if f.name == name:
                other = origin_of(f.id)
                if other is not None and other != src:
                    name = f"{src.stem} ({src.parent.name or 'root'}){src.suffix}"
                break
        try:
            meta = store_in_workspace(name, data, reason=f"opened from {src}")
        except HTTPException as err:
            raise ApiError(err.status_code, "bad_file", str(err.detail)) from err
        set_origin(meta["id"], src)
        sync_mark(meta["id"], target_key(src), hashlib.sha256(data).hexdigest()[:16])   # the two agree right now
        _last_dir[:] = [src.parent]
        return {**meta, "origin": str(src)}


class OriginRequest(BaseModel):
    file: str
    path: str | None = None          # None: forget where this file is exported to


@router.post("/api/local/origin")
def choose_origin(req: OriginRequest, request: Request) -> dict:
    """Set (or forget) the file on this machine that a workspace file is exported to and updated from.
    The file does not have to exist yet: the first Export creates it."""
    _guard(request)
    with lock:
        info = workspace_file(req.file)
        if not req.path:
            set_origin(info.id, None)
            return {"file": info.id, "origin": None}
        dest = _path(req.path)
        _turtle(dest)
        if dest.is_dir() or not dest.parent.is_dir():
            raise ApiError(400, "bad_path", f"The folder {dest.parent} does not exist." if not dest.parent.is_dir() else f"{dest} is a folder.")
        if dest == info.path.resolve():
            raise ApiError(400, "bad_path", "That is the workspace copy itself. Choose the actual file.")
        set_origin(info.id, dest)
        _last_dir[:] = [dest.parent]
        return {"file": info.id, "origin": str(dest), "exists": dest.is_file()}
