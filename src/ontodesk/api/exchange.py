"""Endpoints for exchanging a workspace file with the actual ontology file: compare, export, update."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import os

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from ontodesk.core import store
from ontodesk.core.display import display_term, show_statement
from ontodesk.core.store import ApiError, draft_of, drafts, load_file, lock, write_guard
from ontodesk.core.vocabulary import NS
from ontodesk.versions import workspace as wsmod
from ontodesk.versions.sync import (
    compare_files, file_statements, find_target, origin_of, sync_mark, sync_state, target_key, target_label, targets_of,
)
from ontodesk.versions.tracking import store_in_workspace, workspace_file

router = APIRouter()


class ExchangeRequest(BaseModel):
    file: str
    target: str                  # path of the ontology file, relative to the ontology folder
    direction: str               # "export": workspace -> ontology file; "import": ontology file -> workspace


@router.get("/api/exchange")
def exchange_info(file: str = Query(...)) -> dict:
    """Where the ontology file for a workspace file is, and how the two differ. Changes nothing."""
    info = workspace_file(file)
    entry = load_file(info.id)
    targets = []
    for p in targets_of(info):
        try:
            cmp_ = compare_files(info.base, info.path, p, entry["scan"]["prefixes"])
            st = p.stat()
            targets.append({"path": target_key(p), "full": target_label(p), "size": st.st_size, "writable": os.access(p, os.W_OK),
                            "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds"), **cmp_})
        except OSError:
            continue
    d = drafts.get(file) or draft_of(info)
    origin = origin_of(info.id)
    return {"file": info.id, "name": info.name, "configured": store.EXPORT_ROOT is not None or origin is not None, "folder": store.EXPORT_LABEL, "targets": targets,
            # the file it was opened from; `originMissing`: that file is not there (any more), Export creates it
            "origin": str(origin) if origin else None, "originMissing": bool(origin and not origin.is_file()), "localFiles": store.LOCAL_FILES,
            "protected": bool(info.protected or store.WORKSPACE.config_error), "sync": sync_state(info),
            "unsaved": len(d["ops"]) if d else 0, "version": store.VERSIONS.info(info.id)["current"]}


@router.get("/api/exchange/term")
def exchange_term(file: str = Query(...), target: str = Query(...), iri: str = Query(...)) -> dict:
    """One term in the ontology file and in the workspace file, statement by statement, for a side-by-side view."""
    info = workspace_file(file)
    entry = load_file(info.id)
    tp = find_target(info, target)
    if tp is None or not tp.is_file():
        raise ApiError(404, "no_target", f"No ontology file {target} for {info.name}.")
    prefixes = entry["scan"]["prefixes"]
    mine = file_statements(info.path, info.base).get(iri, frozenset())
    theirs = file_statements(tp, info.base).get(iri, frozenset())
    return {"iri": iri, "display": display_term(iri, {**NS, **prefixes}),
            "workspace": [show_statement(k, prefixes) for k in sorted(mine, key=repr)],
            "ontology": [show_statement(k, prefixes) for k in sorted(theirs, key=repr)]}


@router.post("/api/exchange")
def exchange(req: ExchangeRequest, request: Request) -> dict:
    write_guard(request)
    if req.direction not in ("export", "import"):
        raise ApiError(400, "bad_request", "direction must be export or import.")
    with lock:
        info = workspace_file(req.file)
        target = find_target(info, req.target)
        if target is None or (req.direction == "import" and not target.is_file()):
            raise ApiError(404, "no_target", f"No ontology file {req.target} for {info.name}.")
        d = drafts.get(req.file) or draft_of(info)
        if d and d["ops"]:
            raise ApiError(409, "unsaved", "This file has unsaved changes. Save or discard them first.")
        if req.direction == "export":
            if info.protected or store.WORKSPACE.config_error:
                raise ApiError(403, "protected", f"{info.name} is protected by the workspace settings, so it is not exported.")
            data = info.path.read_bytes()
            try:
                wsmod.atomic_write(target, data)
            except OSError as err:
                raise ApiError(500, "write_failed", f"Could not write the ontology file {req.target}: {err}") from err
            sync_mark(info.id, req.target, hashlib.sha256(data).hexdigest()[:16])
            return {"file": req.file, "direction": "export", "target": req.target, "bytes": len(data), "version": store.VERSIONS.info(info.id)["current"]}
        if info.protected or store.WORKSPACE.config_error:
            raise ApiError(403, "protected", f"{info.name} is protected by the workspace settings and can't be replaced.")
        try:
            data = target.read_bytes()
        except OSError as err:
            raise ApiError(500, "read_failed", f"Could not read the ontology file {req.target}: {err}") from err
        try:
            meta = store_in_workspace(info.name, data, reason="updated from the ontology file")
        except HTTPException as err:
            raise ApiError(err.status_code, "bad_file", str(err.detail)) from err
        sync_mark(info.id, req.target, hashlib.sha256(data).hexdigest()[:16])
        return {"file": req.file, "direction": "import", "target": req.target, "version": meta["version"], "unchanged": meta["existing"]}
