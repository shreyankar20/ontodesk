"""Endpoints for exchanging a workspace file with the actual ontology file: compare, export, update."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import os

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from ontodesk.core import store
from ontodesk.core.display import display_term, show_statement
from ontodesk.core.store import ApiError, BOM, draft_of, drafts, load_file, lock, parse_turtle, write_guard
from ontodesk.core.vocabulary import NS
from ontodesk.editing import edits as editing
from ontodesk.editing.drafts import apply_ops_to_draft, editable
from ontodesk.versions import workspace as wsmod
from ontodesk.versions.sync import (
    compare_files, file_statements, find_target, origin_of, sync_mark, sync_state, target_key, target_label, targets_of,
)
from ontodesk.versions.tracking import own_statements, store_in_workspace, workspace_file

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


class TermRequest(BaseModel):
    file: str
    target: str                  # path of the ontology file, as for /api/exchange
    iri: str
    direction: str               # "export": write this term to the ontology file; "revert": bring the ontology file's version of it into the workspace


def _term_ops(iri: str, have: frozenset, want: frozenset) -> tuple[list[dict], int]:
    """Edits that turn the statements a file has about a term (`have`) into `want`. Statements with a bracketed
    value cannot be written this way and are left as they are; the second result says how many."""
    val = lambda k: {"lit": {"v": k[3][0], "lang": k[3][1], "dt": k[3][2]}} if k[2] == "lit" else {"iri": k[3]}  # noqa: E731
    skipped = sum(1 for k in (have ^ want) if k[2] == "blank")
    add = [k for k in sorted(want - have, key=repr) if k[2] != "blank"]
    drop = [k for k in sorted(have - want, key=repr) if k[2] != "blank"]
    if not have and add:                          # the term is not there yet
        return [{"op": "create", "s": iri, "statements": [{"p": k[1], "o": val(k)} for k in add]}], skipped
    return ([{"op": "remove", "s": iri, "p": k[1], "o": val(k)} for k in drop]
            + [{"op": "add", "s": iri, "p": k[1], "o": val(k)} for k in add]), skipped


@router.post("/api/exchange/term")
def exchange_one_term(req: TermRequest, request: Request) -> dict:
    """One term at a time, instead of the whole file.

    `revert`: the workspace gets the term as the ontology file has it, as an unsaved edit (so it can be looked at,
    undone, and only counts once saved).
    `export`: the ontology file gets the term as the saved workspace file has it; the other terms stay waiting."""
    write_guard(request)
    if req.direction not in ("export", "revert"):
        raise ApiError(400, "bad_request", "direction must be export or revert.")
    with lock:
        info = workspace_file(req.file)
        target = find_target(info, req.target)
        if target is None or not target.is_file():
            raise ApiError(404, "no_target", f"No ontology file {req.target} for {info.name}.")
        theirs_all = file_statements(target, info.base)
        theirs = theirs_all.get(req.iri, frozenset())
        if req.direction == "revert":
            info, entry = editable(req.file)
            live = own_statements([t for t in entry["triples"] if t[0] == req.iri or t[0].startswith("_:")]).get(req.iri, frozenset())
            ops, skipped = _term_ops(req.iri, live, theirs)
            if not ops:
                return {"file": req.file, "direction": "revert", "changed": 0, "skipped": skipped}
            state = apply_ops_to_draft(info, entry, ops)
            return {**state, "direction": "revert", "changed": len(ops), "skipped": skipped}
        if info.protected or store.WORKSPACE.config_error:
            raise ApiError(403, "protected", f"{info.name} is protected by the workspace settings, so it is not exported.")
        if sync_state(info).get("state") != "workspaceChanged":
            raise ApiError(409, "both_changed", "The ontology file has changed as well, so single terms can't be exported. Update first, or export the whole file.")
        mine_all = file_statements(info.path, info.base)
        mine = mine_all.get(req.iri, frozenset())
        ops, skipped = _term_ops(req.iri, theirs, mine)
        if not ops:
            return {"file": req.file, "direction": "export", "changed": 0, "skipped": skipped, "left": 0, "missing": []}
        raw = target.read_bytes()
        bom = raw.startswith(BOM)
        try:
            text = (raw[len(BOM):] if bom else raw).decode("utf-8")
            new = editing.apply_ops(text, info.base, ops, lambda t: parse_turtle(t, info.base)[0])["text"]
        except UnicodeDecodeError as err:
            raise ApiError(422, "bad_file", f"The ontology file {req.target} is not UTF-8 text.") from err
        except editing.EditError as err:
            raise ApiError(422, err.code, f"{err.detail} Export the whole file instead.") from err
        data = (BOM if bom else b"") + new.encode("utf-8")
        try:
            wsmod.atomic_write(target, data)
        except OSError as err:
            raise ApiError(500, "write_failed", f"Could not write the ontology file {req.target}: {err}") from err
        # The workspace is still ahead for the other terms: the ontology file as it is now is the point from which
        # that is measured. (When nothing is left, the two say the same and the next look marks them as agreeing.)
        mine_raw = info.path.read_bytes()
        sync_mark(info.id, req.target, hashlib.sha256(mine_raw if mine_raw == data else data).hexdigest()[:16])
        after = file_statements(target, info.base)
        left = sum(1 for k in set(mine_all) | set(after) if mine_all.get(k) != after.get(k))
        # terms it now points to that the ontology file does not describe yet (they are still waiting to be exported)
        missing = sorted({k[3] for k in mine - theirs if k[2] == "iri" and k[3] in mine_all and k[3] not in after})
        pre = {**NS, **load_file(info.id)["scan"]["prefixes"]}
        return {"file": req.file, "direction": "export", "changed": len(ops), "skipped": skipped, "left": left,
                "missing": [display_term(m, pre) for m in missing]}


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
