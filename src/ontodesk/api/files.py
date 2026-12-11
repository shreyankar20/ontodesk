"""Endpoints for the file list: list, upload, delete, clear, read the source, download."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
import shutil

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from ontodesk.core import store
from ontodesk.core.store import (
    ApiError, check_id, clean_name, drafts, file_info, file_summary, forget_file, is_writable, load_file, lock,
    MAX_UPLOAD_BYTES, meta_path, store_upload, ttl_path, version_cache, write_guard,
)
from ontodesk.versions import spaces
from ontodesk.versions import workspace as wsmod
from ontodesk.versions.sync import origin_of, sync_load, sync_state
from ontodesk.versions.tracking import store_in_workspace

router = APIRouter()


UPLOAD_READONLY = "Uploaded files are read-only. To edit, run the app with a workspace folder and open the file from there."


def _workspace_label() -> str:
    """The folder of the active workspace as the user knows it (inside a container the path is a mount point)."""
    from ontodesk.core import places
    return places.shown(store.WORKSPACE.root)


@router.get("/api/files")
def list_files() -> dict:
    metas = []
    if store.UPLOAD_DIR.exists():
        for p in store.UPLOAD_DIR.glob("*.json"):
            try:
                m = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            metas.append({**m, "source": "upload", "writable": False, "readonlyReason": UPLOAD_READONLY, "dirty": 0})
    metas.sort(key=lambda m: m.get("uploaded", ""), reverse=True)
    known = sync_load() if store.WORKSPACE.root is not None else {}
    from ontodesk.core import places
    from ontodesk.core import vocab
    words = set(vocab.files()) if store.WORKSPACE.root is not None else set()      # vocabulary files have a page of their own
    ws_files = sorted(({**file_summary(info), "sync": sync_state(info, known), "origin": str(origin_of(info.id) or ""), "where": places.shown(info.path),
                        "vocabulary": info.name in words}
                       for info in store.WORKSPACE.files().values()), key=lambda m: m["name"].lower())
    return {"files": ws_files + metas,
            "workspace": {"root": str(store.WORKSPACE.root), "configError": store.WORKSPACE.config_error,
                          # inside a container the root is a mount point; the label says which folder it really is
                          "label": _workspace_label(), "space": spaces.active(),
                          "exportFolder": store.EXPORT_LABEL if store.EXPORT_ROOT else ""} if store.WORKSPACE.root else None,
            "localFiles": store.LOCAL_FILES, "canReveal": places.can_reveal() if store.WORKSPACE.root else False}


@router.post("/api/files", status_code=201)
async def upload_file(file: UploadFile = File(...)) -> dict:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    if not data.strip():
        raise HTTPException(400, "The file is empty.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as err:
        raise HTTPException(400, "The file is not UTF-8 text.") from err
    name = clean_name(file.filename or "upload.ttl")
    if store.WORKSPACE.root is not None:           # the normal case: an upload becomes a file in the workspace folder
        return await run_in_threadpool(store_in_workspace, name, data)
    fid = hashlib.sha256(data).hexdigest()[:12]
    return await run_in_threadpool(store_upload, fid, name, text)


class RevealBody(BaseModel):
    id: str | None = None            # a workspace file
    what: str | None = None          # "vocabulary" | "workspace"


@router.post("/api/files/reveal", status_code=204)
def reveal_file(body: RevealBody, request: Request) -> None:
    """Open the file manager of this machine at a file of the workspace. Only files the app knows, never a given path."""
    write_guard(request)
    from ontodesk.core import places, vocab
    if store.WORKSPACE.root is None:
        raise HTTPException(400, "There is no workspace.")
    if body.what == "workspace":
        places.reveal(store.WORKSPACE.root)
    elif body.what == "vocabulary":
        places.reveal(vocab._path() if vocab._path().is_file() else store.WORKSPACE.root)
    else:
        info = file_info(body.id or "")
        if info.source == "upload":
            raise HTTPException(409, "An uploaded copy has no place in a folder of yours.")
        places.reveal(info.path)


@router.delete("/api/files/{fid}", status_code=204)
def delete_file(fid: str, request: Request) -> None:
    info = file_info(fid)
    if info.source != "upload":
        write_guard(request)
        if info.protected or store.WORKSPACE.config_error:
            raise HTTPException(403, f"{info.name} is protected by the workspace settings and can't be deleted from the app.")
        with lock:
            # not erased: moved to .ontodesk/trash in the workspace, where it can be picked up again by hand
            trash = store.WORKSPACE.root / wsmod.VERSIONS_DIR / "trash"
            trash.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(info.path, trash / f"{datetime.now():%Y%m%d-%H%M%S}_{info.name.replace('/', '_')}")
            except OSError as err:
                raise HTTPException(500, f"Could not delete {info.name}: {err}") from err
            drafts.pop(fid, None)
            store.DRAFTS.drop(info.path)
            store.WORKSPACE.invalidate()
        forget_file(fid)
        return
    with lock:
        ttl_path(fid).unlink(missing_ok=True)
        meta_path(fid).unlink(missing_ok=True)
    forget_file(fid)


class ClearRequest(BaseModel):
    what: str                    # "file": earlier versions of one file | "remove": one file with everything kept about it |
                                 # "history": earlier versions of every file | "workspace": the working copies as well
    file: str | None = None      # with "file": its id


def _trash_dir():
    return store.WORKSPACE.root / wsmod.VERSIONS_DIR / "trash"


def _history_counts() -> dict:
    """How many earlier versions are kept, and of how many files (files that left the workspace included)."""
    files = versions = 0
    root = store.WORKSPACE.root / wsmod.VERSIONS_DIR / "versions"
    if root.is_dir():
        for d in root.iterdir():
            if not d.is_dir():
                continue
            ver = store.VERSIONS.info(d.name)
            n = sum(1 for v in ver["versions"] if v["n"] != ver["current"])
            if n:
                files += 1
                versions += n
    return {"files": files, "versions": versions}


@router.get("/api/clear")
def clear_preview() -> dict:
    """What clearing would remove, so the user can be told before confirming."""
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "There is no workspace to clear.")
    known = sync_load()
    infos = list(store.WORKSPACE.files(max_age=0).values())
    locked = bool(store.WORKSPACE.config_error)
    per_file = []
    for i in infos:
        ver = store.VERSIONS.info(i.id)
        n = sum(1 for v in ver["versions"] if v["n"] != ver["current"])
        per_file.append({"id": i.id, "name": i.name, "versions": n, "removable": not (i.protected or locked),
                         "unsaved": bool(file_summary(i).get("dirty")),
                         "notExported": sync_state(i, known).get("state") in ("workspaceChanged", "bothChanged")})
    return {
        "history": {**_history_counts(), "perFile": sorted(per_file, key=lambda f: f["name"].lower())},
        "workspace": {
            "files": [i.name for i in infos if not (i.protected or locked)],
            "kept": [i.name for i in infos if i.protected or locked],
            "unsaved": [i.name for i in infos if file_summary(i).get("dirty")],
            "notExported": [i.name for i in infos if sync_state(i, known).get("state") in ("workspaceChanged", "bothChanged")],
        },
    }


@router.post("/api/clear")
def clear(req: ClearRequest, request: Request) -> dict:
    """Clear the history of one file or of every file, or the whole workspace. The actual ontology files are never touched.

    `file`, `history`: earlier versions of files and of terms go; current contents and unsaved edits stay.
    `workspace`: also the working copies (moved to the trash folder, not erased), their unsaved edits, and
    the remembered places they were opened from. Files protected by the workspace settings stay."""
    write_guard(request)
    if req.what not in ("file", "remove", "history", "workspace"):
        raise ApiError(422, "bad_request", "Unknown choice.")
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "There is no workspace to clear.")
    state = store.WORKSPACE.root / wsmod.VERSIONS_DIR
    if req.what in ("file", "remove"):
        info = file_info(check_id(req.file or ""))
        if info.source != "workspace":
            raise ApiError(400, "no_history", "Only files in the workspace have a history.")
        if req.what == "remove" and (info.protected or store.WORKSPACE.config_error):
            raise ApiError(403, "protected", f"{info.name} is protected by the workspace settings and can't be removed from the app.")
        with lock:
            if req.what == "remove":               # the working copy goes to the trash; nothing about it is kept
                try:
                    _trash_dir().mkdir(parents=True, exist_ok=True)
                    os.replace(info.path, _trash_dir() / f"{datetime.now():%Y%m%d-%H%M%S}_{info.name.replace('/', '_')}")
                except OSError as err:
                    raise ApiError(500, "write_failed", f"Could not remove {info.name}: {err}") from err
                drafts.pop(info.id, None)
                store.DRAFTS.drop(info.path)
                for name in ("origins.json", "sync.json"):
                    try:
                        data = json.loads((state / name).read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    if isinstance(data, dict) and data.pop(info.id, None) is not None:
                        wsmod.atomic_write(state / name, json.dumps(data, indent=1).encode("utf-8"))
            ver = store.VERSIONS.info(info.id)
            n = sum(1 for v in ver["versions"] if v["n"] != ver["current"])
            try:
                shutil.rmtree(state / "versions" / info.id)
            except FileNotFoundError:
                pass
            except OSError as err:
                raise ApiError(500, "write_failed", f"Could not remove the history of {info.name}: {err}") from err
            for key in [k for k in version_cache if k[0] == info.id]:
                del version_cache[key]
            forget_file(info.id)
            store.WORKSPACE.invalidate()
        return {"what": req.what, "versions": n, "files": 1 if n else 0, "moved": [info.name] if req.what == "remove" else [], "kept": []}
    with lock:
        counts = _history_counts()
        moved, kept = [], []
        if req.what == "workspace":
            locked = bool(store.WORKSPACE.config_error)
            stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
            for info in list(store.WORKSPACE.files(max_age=0).values()):
                if info.protected or locked:
                    kept.append(info.name)
                    continue
                try:
                    _trash_dir().mkdir(parents=True, exist_ok=True)
                    os.replace(info.path, _trash_dir() / f"{stamp}_{info.name.replace('/', '_')}")
                except OSError as err:
                    raise ApiError(500, "write_failed", f"Could not remove {info.name}: {err}") from err
                moved.append(info.name)
                drafts.pop(info.id, None)
                store.DRAFTS.drop(info.path)
                forget_file(info.id)
            staying = {i.id for i in store.WORKSPACE.files(max_age=0).values()}
            for name in ("origins.json", "sync.json"):     # where files were opened from, and what was last exported
                try:
                    data = json.loads((state / name).read_text(encoding="utf-8"))
                    left = {k: v for k, v in data.items() if k in staying}   # files that stay keep their place
                except (OSError, ValueError, AttributeError):
                    left = {}
                if left:
                    wsmod.atomic_write(state / name, json.dumps(left, indent=1).encode("utf-8"))
                else:
                    (state / name).unlink(missing_ok=True)
        try:
            shutil.rmtree(state / "versions")
        except FileNotFoundError:
            pass
        except OSError as err:
            raise ApiError(500, "write_failed", f"Could not remove the history: {err}") from err
        version_cache.clear()
        for info in store.WORKSPACE.files(max_age=0).values():
            forget_file(info.id)                   # the file list shows version numbers
        store.WORKSPACE.invalidate()
    return {"what": req.what, "versions": counts["versions"], "files": counts["files"], "moved": moved, "kept": kept}


@router.get("/api/files/{fid}/source")
def file_source(fid: str) -> dict:
    entry = load_file(check_id(fid))
    scan = entry["scan"]
    writable, reason = is_writable(entry["info"], entry)
    return {
        "id": fid, "name": entry["meta"]["name"], "text": entry["text"],
        "rev": entry["rev"], "writable": writable, "readonlyReason": reason, "dirty": entry["dirty"],
        "lineCount": scan["line_count"], "prefixes": scan["prefixes"], "bases": scan.get("bases", []), "chunks": scan["chunks"],
    }


@router.get("/api/files/{fid}/download")
def download_file(fid: str) -> FileResponse:
    info = file_info(fid)
    return FileResponse(info.path, media_type="text/turtle", filename=info.name.rsplit("/", 1)[-1])
