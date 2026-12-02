"""Endpoints for the file list: list, upload, delete, read the source, download."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from ontodesk.core import store
from ontodesk.core.store import (
    check_id, clean_name, drafts, file_info, file_summary, forget_file, is_writable, load_file, lock,
    MAX_UPLOAD_BYTES, meta_path, store_upload, ttl_path, write_guard,
)
from ontodesk.versions import workspace as wsmod
from ontodesk.versions.sync import origin_of, sync_load, sync_state
from ontodesk.versions.tracking import store_in_workspace

router = APIRouter()


UPLOAD_READONLY = "Uploaded files are read-only. To edit, run the app with a workspace folder and open the file from there."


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
    ws_files = sorted(({**file_summary(info), "sync": sync_state(info, known), "origin": str(origin_of(info.id) or "")}
                       for info in store.WORKSPACE.files().values()), key=lambda m: m["name"].lower())
    return {"files": ws_files + metas,
            "workspace": {"root": str(store.WORKSPACE.root), "configError": store.WORKSPACE.config_error,
                          # inside a container the root is a mount point; the label says which folder it really is
                          "label": os.environ.get("ONTODESK_WORKSPACE_LABEL") or str(store.WORKSPACE.root),
                          "exportFolder": store.EXPORT_LABEL if store.EXPORT_ROOT else ""} if store.WORKSPACE.root else None,
            "localFiles": store.LOCAL_FILES}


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
