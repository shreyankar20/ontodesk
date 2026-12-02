"""Endpoints for editing: preview the impact of a change, edit, undo, redo, discard, save."""

from __future__ import annotations

import hashlib

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ontodesk.core import store
from ontodesk.core.store import (
    ApiError, BOM, check_id, drafts, file_info, forget_file, HISTORY_LIMIT, is_writable, load_file, lock, now_iso,
    parse_turtle, persist_draft, replay_ops, write_guard,
)
from ontodesk.editing import edits as editing
from ontodesk.editing.drafts import apply_ops_to_draft, draft_state, editable, impact_of_ops, split_draft
from ontodesk.versions import workspace as wsmod
from ontodesk.versions.tracking import note_change, track_file

router = APIRouter()


class EditRequest(BaseModel):
    file: str
    rev: str | None = None
    ops: list[dict] = Field(..., min_length=1, max_length=200)
    dryRun: bool = False


class FileRequest(BaseModel):
    file: str
    force: bool = False
    term: str | None = None      # save / discard: only the unsaved edits of this term


@router.post("/api/impact")
def impact(req: EditRequest, request: Request) -> dict:
    """What a change would affect: breaks, follow-ups (with the edits that would make them) and notes. Changes nothing."""
    write_guard(request)
    with lock:
        info, entry = editable(req.file)
        return {"file": req.file, **impact_of_ops(info, entry, req.ops)}


@router.post("/api/edit")
def edit(req: EditRequest, request: Request) -> dict:
    write_guard(request)
    with lock:
        info, entry = editable(req.file)
        if req.rev and req.rev != entry["rev"]:
            raise ApiError(409, "stale", "The file changed since you loaded it. It has been reloaded; please try again.", rev=entry["rev"])
        return apply_ops_to_draft(info, entry, req.ops, req.dryRun)


class RenameRequest(BaseModel):
    iri: str
    to: str
    dryRun: bool = False


@router.post("/api/rename")
def rename(req: RenameRequest, request: Request) -> dict:
    """Give a term a new IRI in every workspace file that writes it. With dryRun: only report what would change.

    Either every editable file that mentions the term is changed, or none is. Files that mention it but can't
    be edited are listed, so the user knows where the old name remains."""
    write_guard(request)
    with lock:
        try:
            editing.check_iri(req.to)
        except editing.EditError as err:
            raise ApiError(400, err.code, err.detail) from err
        todo, files = [], []
        for f in store.WORKSPACE.files().values():
            try:
                entry = load_file(f.id)
            except HTTPException:
                continue
            triples = entry["triples"]
            if any(t[0] == req.to for t in triples):
                raise ApiError(409, "exists", f"A term with the new IRI already exists in {f.name}; renaming would merge the two.")
            count = sum(1 for t in triples if req.iri in (t[0], t[1], t[2]))
            if not count:
                continue
            ok, reason = is_writable(f, entry)
            row = {"file": f.id, "name": f.name, "statements": count, "status": "ok" if ok else "readonly", "reason": None if ok else reason}
            files.append(row)
            if ok:
                todo.append((f, entry, row))
        if not files:
            raise ApiError(404, "not_found", "No workspace file writes that term.")
        op = {"op": "rename", "s": req.iri, "to": req.to}
        for f, entry, row in todo:                   # try everything first: all or nothing
            try:
                apply_ops_to_draft(f, entry, [op], dry=True)
            except ApiError as err:
                row["status"], row["reason"] = "failed", err.detail
        failed = [r for r in files if r["status"] == "failed"]
        if req.dryRun or failed or not todo:
            return {"applied": False, "files": files}
        for f, entry, row in todo:
            apply_ops_to_draft(f, load_file(f.id), [op])
        return {"applied": True, "files": files}


@router.get("/api/changes")
def changes(file: str = Query(...)) -> dict:
    check_id(file)
    return draft_state(file)


@router.post("/api/undo")
def undo(req: FileRequest, request: Request) -> dict:
    write_guard(request)
    with lock:
        info, entry = editable(req.file)
        d = drafts.get(req.file)
        if not d or not d["ops"]:
            raise ApiError(400, "nothing", "Nothing to undo.")
        op = d["ops"].pop()
        d["redo"].append(op)
        if d["history"]:
            d["text"] = d["history"].pop()          # exactly the text as it was before that edit
        else:                                       # after a restart: rebuild from the file on disk
            disk = info.path.read_bytes()
            text = (disk[len(BOM):] if disk.startswith(BOM) else disk).decode("utf-8")
            d["text"], d["ops"], lost = replay_ops(text, info.base, d["ops"])
            d["conflicts"] += lost
        d["version"] += 1
        persist_draft(info, d)
        if not d["ops"] and not d["redo"]:
            drafts.pop(req.file, None)
        forget_file(req.file)
        return draft_state(req.file)


@router.post("/api/redo")
def redo(req: FileRequest, request: Request) -> dict:
    write_guard(request)
    with lock:
        info, entry = editable(req.file)
        d = drafts.get(req.file)
        if not d or not d["redo"]:
            raise ApiError(400, "nothing", "Nothing to redo.")
        op = d["redo"][-1]
        try:
            result = editing.apply_ops(entry["text"], info.base, [op], lambda t: entry["triples"] if t is entry["text"] else parse_turtle(t, info.base)[0])
        except editing.EditError as err:
            raise ApiError(422, err.code, err.detail) from err
        d["redo"].pop()
        d["history"].append(entry["text"])
        del d["history"][:-HISTORY_LIMIT]
        d["ops"].append(op)
        d["text"] = result["text"]
        d["version"] += 1
        persist_draft(info, d)
        forget_file(req.file)
        return draft_state(req.file)


@router.post("/api/discard")
def discard(req: FileRequest, request: Request) -> dict:
    write_guard(request)
    with lock:
        info = file_info(req.file)
        d = drafts.get(req.file)
        if req.term and d and d["ops"]:             # only the edits of one term; the others stay as they are
            info, entry = editable(req.file)
            d = drafts[req.file]
            part = split_draft(info, entry, d, req.term, keep_chosen=False)
            d.update(ops=part["rest"], text=part["text"], redo=[], history=[], version=d["version"] + 1)
            persist_draft(info, d)
            forget_file(req.file)
            return {**draft_state(req.file), "discarded": len(part["chosen"])}
        drafts.pop(req.file, None)
        store.DRAFTS.drop(info.path)
        forget_file(req.file)
        return draft_state(req.file)


@router.post("/api/save")
def save(req: FileRequest, request: Request) -> dict:
    write_guard(request)
    with lock:
        info, entry = editable(req.file)           # re-reads the file if it changed on disk and re-applies the draft
        d = drafts.get(req.file)
        if not d or not d["ops"]:
            if d:
                persist_draft(info, None)
            return {**draft_state(req.file), "saved": 0}
        if d["conflicts"] and not req.force:
            raise ApiError(409, "conflicts", "The file changed on disk and some of your changes no longer apply. Review them, then save again.",
                           **{k: v for k, v in draft_state(req.file).items() if k in ("conflicts", "changes")})
        raw = info.path.read_bytes()
        if hashlib.sha256(raw).hexdigest()[:16] != d["base_rev"]:
            forget_file(req.file)
            raise ApiError(409, "stale", "The file changed on disk just now. It has been reloaded; please save again.")
        # only the edits of one term: the file gets those, the others stay unsaved on top of the new content
        part = split_draft(info, entry, d, req.term, keep_chosen=True) if req.term else None
        if part and not part["rest"]:
            part = None                             # it was everything there is: an ordinary save
        data = (BOM if entry["bom"] else b"") + (part["saved_text"] if part else d["text"]).encode("utf-8")
        try:
            track_file(info.id, info.name, info.base, info.path)
            wsmod.atomic_write(info.path, data)
            now_v = store.VERSIONS.add(info.id, info.name, raw, data, "saved in the app", now_iso())
            note_change(info.id, info.base, raw, data, "saved in the app", now_iso(), now_v)
        except OSError as err:
            raise ApiError(500, "write_failed", f"Could not write {info.name}: {err}") from err
        saved = len(part["chosen"]) if part else len(d["ops"])
        if part:
            d.update(base_rev=hashlib.sha256(data).hexdigest()[:16], ops=part["rest"], text=part["text"], redo=[], history=[], version=d["version"] + 1)
            persist_draft(info, d)
        else:
            drafts.pop(req.file, None)
            store.DRAFTS.drop(info.path)
        forget_file(req.file)
        store.WORKSPACE.invalidate()
        return {**draft_state(req.file), "saved": saved}
