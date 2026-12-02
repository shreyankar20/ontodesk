"""Endpoints for versions of files and of single terms: list, compare, and go back."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from ontodesk.core import store
from ontodesk.core.display import display_term, show_statement
from ontodesk.core.store import ApiError, draft_of, drafts, forget_file, is_writable, load_file, lock, now_iso, write_guard
from ontodesk.core.vocabulary import namespace_of, NS
from ontodesk.editing.drafts import apply_ops_to_draft, draft_state, editable, impact_of_ops
from ontodesk.versions import node_versions as nvmod
from ontodesk.versions import workspace as wsmod
from ontodesk.versions.tracking import (
    note_change, own_statements, track_file, version_statements, VERSION_TERMS_SHOWN, workspace_file,
)

router = APIRouter()


class RestoreRequest(BaseModel):
    file: str
    version: int                 # a version of the file, or (with `iri`) a version of that term
    iri: str | None = None
    preview: bool = False        # with `iri`: only report what the version says and what using it would change


@router.get("/api/versions")
def versions(file: str = Query(...)) -> dict:
    info = workspace_file(file)
    with lock:
        track_file(info.id, info.name, info.base, info.path)
    ver = store.VERSIONS.info(info.id)
    rows = [{**{k: v[k] for k in ("n", "saved", "size", "reason")}, "current": v["n"] == ver["current"]} for v in ver["versions"]]
    if not any(r["current"] for r in rows):       # nothing stored yet for the content in the file now
        try:
            st = info.path.stat()
            rows.append({"n": ver["current"], "saved": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds"),
                         "size": st.st_size, "reason": "", "current": True})
        except OSError:
            rows.append({"n": ver["current"], "saved": "", "size": 0, "reason": "", "current": True})
    rows.sort(key=lambda r: r["n"])
    return {"file": info.id, "name": info.name, "current": ver["current"], "keep": wsmod.MAX_VERSIONS, "versions": rows}


@router.get("/api/versions/changes")
def version_changes(file: str = Query(...), version: int | None = Query(None, description="Only this version; default: all kept versions")) -> dict:
    """For each kept version of a file: which terms differ from the version before it (added, removed, changed)."""
    info = workspace_file(file)
    with lock:
        track_file(info.id, info.name, info.base, info.path)
    entry = load_file(info.id)
    pre = {**NS, **entry["scan"]["prefixes"]}
    ver = store.VERSIONS.info(info.id)
    vs = ver["versions"]
    out = []
    for i, v in enumerate(vs):
        if version is not None and v["n"] != version:
            continue
        item = {"n": v["n"], "current": v["n"] == ver["current"], "comparedWith": vs[i - 1]["n"] if i else None}
        if i:
            a, b = version_statements(info, vs[i - 1]), version_statements(info, v)
            added, removed = sorted(set(b) - set(a)), sorted(set(a) - set(b))
            changed = sorted(k for k in set(a) & set(b) if a[k] != b[k])
            terms = ([{"iri": k, "display": display_term(k, pre), "kind": "changed"} for k in changed]
                     + [{"iri": k, "display": display_term(k, pre), "kind": "added"} for k in added]
                     + [{"iri": k, "display": display_term(k, pre), "kind": "removed"} for k in removed])
            item.update(changed=len(changed), added=len(added), removed=len(removed),
                        terms=terms[:VERSION_TERMS_SHOWN], more=max(0, len(terms) - VERSION_TERMS_SHOWN),
                        # all of them, for marking the graph (ids only)
                        addedIris=added, changedIris=changed)
        out.append(item)
    return {"file": info.id, "name": info.name, "current": ver["current"], "versions": out}


@router.get("/api/versions/term")
def version_term(file: str = Query(...), version: int = Query(...), iri: str = Query(...)) -> dict:
    """One term in a version of the file and in the version before it, statement by statement."""
    info = workspace_file(file)
    entry = load_file(info.id)
    prefixes = entry["scan"]["prefixes"]
    vs = store.VERSIONS.info(info.id)["versions"]
    i = next((k for k, v in enumerate(vs) if v["n"] == version), None)
    if i is None:
        raise ApiError(404, "no_version", f"Version {version} of {info.name} is not kept.")
    after = version_statements(info, vs[i]).get(iri, frozenset())
    before = version_statements(info, vs[i - 1]).get(iri, frozenset()) if i else frozenset()
    return {"iri": iri, "display": display_term(iri, {**NS, **prefixes}), "version": version, "comparedWith": vs[i - 1]["n"] if i else None,
            "before": [show_statement(k, prefixes) for k in sorted(before, key=repr)],
            "after": [show_statement(k, prefixes) for k in sorted(after, key=repr)]}


@router.get("/api/history")
def history(file: str = Query(...), iri: str = Query(..., description="The term's IRI")) -> dict:
    """The versions of one term: what it said in each, as changes from its version before."""
    info = workspace_file(file)
    if iri.startswith("_:"):
        raise ApiError(400, "bad_request", "Anonymous nodes have no history of their own; look at the term they belong to.")
    with lock:
        track_file(info.id, info.name, info.base, info.path)
    entry = load_file(info.id)
    prefixes = entry["scan"]["prefixes"]
    live = own_statements([t for t in entry["triples"] if t[0] == iri or t[0].startswith("_:")]).get(iri, frozenset())
    e = store.NODES.entry(info.id, iri)
    out = []
    if not e or not e["versions"]:
        out.append({"n": 1, "current": bool(live), "saved": "", "reason": "", "fileVersion": None, "statements": len(live), "added": [], "removed": [],
                    "status": "only version" if live else "not in the file"})
        current, content = (1 if live else None), live
    else:
        prev = None
        for v in e["versions"]:
            keys = {nvmod.keyed(x) for x in v["statements"]}
            item = {"n": v["n"], "current": v["n"] == e["current"], "saved": v.get("saved") or "", "reason": v.get("reason") or "",
                    "fileVersion": v.get("file_version"), "statements": len(keys), "blank": sum(1 for k in keys if k[2] == "blank")}
            if prev is None:
                item.update(status="oldest kept", added=[], removed=[])
            else:
                item.update(status="changed", added=[show_statement(k, prefixes) for k in sorted(keys - prev, key=repr)],
                            removed=[show_statement(k, prefixes) for k in sorted(prev - keys, key=repr)])
            out.append(item)
            prev = keys
        current = e["current"]
        content = next(({nvmod.keyed(x) for x in v["statements"]} for v in e["versions"] if v["n"] == current), frozenset())
    return {"file": info.id, "iri": iri, "display": display_term(iri, prefixes), "current": current, "keep": wsmod.MAX_VERSIONS, "versions": out,
            "removed": (e or {}).get("removed"), "present": bool(live),
            # unsaved edits are not a version yet: say so when the term on screen differs from its current version
            "unsavedChanges": bool(entry["dirty"]) and set(live) != set(content)}


@router.post("/api/restore")
def restore(req: RestoreRequest, request: Request) -> dict:
    """Go back to an earlier version: the whole file, or (with `iri`) only what the file says about one term."""
    write_guard(request)
    with lock:
        info = workspace_file(req.file)
        if req.iri:
            entry = load_file(info.id)
            track_file(info.id, info.name, info.base, info.path)
            e = store.NODES.entry(info.id, req.iri)
            nv = next((x for x in (e or {}).get("versions", []) if x["n"] == req.version), None)
            if nv is None:
                raise ApiError(404, "no_version", f"Version {req.version} of this term is not kept.")
            old = {nvmod.keyed(x) for x in nv["statements"]}
            new = set(own_statements([t for t in entry["triples"] if t[0] == req.iri or t[0].startswith("_:")]).get(req.iri, frozenset()))
            skipped = sum(1 for k in (old ^ new) if k[2] == "blank")
            val = lambda k: {"lit": {"v": k[3][0], "lang": k[3][1], "dt": k[3][2]}} if k[2] == "lit" else {"iri": k[3]}  # noqa: E731
            ops = [{"op": "remove", "s": req.iri, "p": k[1], "o": val(k)} for k in sorted(new - old, key=repr) if k[2] != "blank"]
            ops += [{"op": "add", "s": req.iri, "p": k[1], "o": val(k)} for k in sorted(old - new, key=repr) if k[2] != "blank"]
            if req.preview:
                prefixes = entry["scan"]["prefixes"]
                writable, why = is_writable(info, entry)
                problem = None if writable else why
                if writable and ops:
                    try:        # try it on a copy, so the user hears now if it can't be written
                        apply_ops_to_draft(info, entry, ops, dry=True)
                    except ApiError as err:
                        problem = err.detail
                # terms of this ontology that the version points to but that the file no longer describes
                subjects = {t[0] for t in entry["triples"]}
                home = namespace_of(req.iri)
                missing = sorted({k[3] for k in old - new if k[2] == "iri" and k[3] not in subjects and namespace_of(k[3]) == home})
                d = drafts.get(req.file)
                return {"impact": impact_of_ops(info, entry, ops) if writable and ops and not problem else {"breaks": [], "followUps": [], "notes": []},
                        "file": req.file, "iri": req.iri, "display": display_term(req.iri, prefixes), "version": req.version,
                        "saved": nv.get("saved") or "", "reason": nv.get("reason") or "", "fileVersion": nv.get("file_version"),
                        "content": [show_statement(k, prefixes) for k in sorted(old, key=repr)],
                        "toAdd": [show_statement(k, prefixes) for k in sorted(old - new, key=repr)],
                        "toRemove": [show_statement(k, prefixes) for k in sorted(new - old, key=repr)],
                        "skipped": skipped, "missing": [{"iri": m, "display": display_term(m, prefixes)} for m in missing],
                        "present": bool(new), "otherUnsaved": len(d["ops"]) if d else 0, "writable": writable, "problem": problem,
                        "fileName": info.name, "fileVersionNow": store.VERSIONS.info(info.id)["current"]}
            info, entry = editable(req.file)
            if not ops:
                return {**draft_state(req.file), "restored": 0, "skipped": skipped, "version": req.version}
            state = apply_ops_to_draft(info, entry, ops)
            return {**state, "restored": len(ops), "skipped": skipped, "version": req.version}
        ver = store.VERSIONS.info(info.id)
        if not any(x["n"] == req.version for x in ver["versions"]):
            raise ApiError(404, "no_version", f"Version {req.version} of {info.name} is not kept (only the last {wsmod.MAX_VERSIONS} are).")
        writable, reason = is_writable(info)
        if not writable:
            raise ApiError(403, "protected" if info.protected else "readonly", reason)
        d = drafts.get(req.file) or draft_of(info)
        if d and d["ops"]:
            raise ApiError(409, "unsaved", "This file has unsaved changes. Save or discard them first, then go back to the earlier version.")
        track_file(info.id, info.name, info.base, info.path)
        current = info.path.read_bytes()
        data = store.VERSIONS.switch(info.id, info.name, current, req.version, now_iso())
        if data is None:
            raise ApiError(404, "no_version", f"Version {req.version} of {info.name} is no longer on disk.")
        if current != data:
            try:
                wsmod.atomic_write(info.path, data)
            except OSError as err:      # the file still holds the old content; the marker follows it on the next change
                raise ApiError(500, "write_failed", f"Could not write {info.name}: {err}") from err
            note_change(info.id, info.base, current, data, f"file switched to version {req.version}", now_iso(), req.version)
        drafts.pop(req.file, None)
        store.DRAFTS.drop(info.path)
        forget_file(req.file)
        store.WORKSPACE.invalidate()
        return {"file": req.file, "restored": req.version, "version": store.VERSIONS.info(info.id)["current"]}
