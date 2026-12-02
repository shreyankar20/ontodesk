"""Unsaved changes to a file: applying edit operations to the draft, describing them, and working out what they affect."""

from __future__ import annotations

from collections import OrderedDict

from fastapi import HTTPException

from ontodesk.core import store
from ontodesk.core.display import display_term, show_statement
from ontodesk.core.store import (
    ApiError, BOM, drafts, file_info, forget_file, HISTORY_LIMIT, is_writable, load_file, parse_turtle,
    persist_draft,
)
from ontodesk.core.vocabulary import NS
from ontodesk.editing import edits as editing
from ontodesk.editing import impact as impmod
from ontodesk.versions import workspace as wsmod
from ontodesk.versions.tracking import own_statements


def editable(fid: str) -> tuple[wsmod.FileInfo, dict]:
    info = file_info(fid)
    entry = load_file(fid)
    ok, reason = is_writable(info, entry)
    if not ok:
        raise ApiError(403, "protected" if info.protected else "readonly", reason)
    return info, entry


def _describe_op(op: dict, prefixes: dict) -> dict:
    def val(o):
        if (o or {}).get("iri"):
            return {"iri": o["iri"], "display": display_term(o["iri"], prefixes)}
        lit = (o or {}).get("lit") or {}
        return {"v": lit.get("v", ""), "lang": lit.get("lang") or "", "dt": display_term(lit["dt"], prefixes) if lit.get("dt") else ""}
    d = {"op": op.get("op"), "s": op.get("s"), "p": op.get("p"),
         "sDisplay": display_term(op.get("s", ""), prefixes), "pDisplay": display_term(op.get("p") or "", prefixes)}
    if op.get("op") == "create":
        d["text"] = f"New term {d['sDisplay']}"
    elif op.get("op") == "delete":
        d["text"] = f"Deleted term {d['sDisplay']}"
    elif op.get("op") == "rename":
        d["to"], d["toDisplay"] = op.get("to"), display_term(op.get("to") or "", prefixes)
        d["text"] = f"Renamed {d['sDisplay']} to {d['toDisplay']}"
    elif op.get("op") == "replace":
        d["old"], d["new"] = val(op.get("old")), val(op.get("new"))
    else:
        d["value"] = val(op.get("o"))
    return d


_disk_tuples_cache: "OrderedDict[tuple, list]" = OrderedDict()   # (file id, content hash) -> statements of the file on disk


def _other_files(fid: str) -> dict:
    """Statements of every other workspace file, by name (files that can't be read are skipped)."""
    out = {}
    for other in store.WORKSPACE.files().values():
        if other.id == fid:
            continue
        try:
            out[other.name] = load_file(other.id)["triples"]
        except HTTPException:
            continue
    return out


def _impact(fid: str, before: list, after: list, prefixes: dict) -> dict:
    pre = {**NS, **prefixes}
    return impmod.analyse(before, after, _other_files(fid), lambda iri: display_term(iri, pre))


def impact_of_ops(info: wsmod.FileInfo, entry: dict, ops: list[dict]) -> dict:
    """What applying `ops` on top of the file as it is on screen would affect. Nothing is changed."""
    try:
        result = editing.apply_ops(entry["text"], info.base, ops, lambda t: entry["triples"] if t is entry["text"] else parse_turtle(t, info.base)[0])
    except editing.EditError as err:
        return {"breaks": [], "followUps": [], "notes": [], "problem": err.detail}
    return _impact(info.id, entry["triples"], parse_turtle(result["text"], info.base)[0], entry["scan"]["prefixes"])


def _saved_tuples(info: wsmod.FileInfo, entry: dict) -> list | None:
    """Statements of the file as it is on disk (without the unsaved changes)."""
    key = (info.id, entry["disk_rev"])
    before = _disk_tuples_cache.get(key)
    if before is None:
        try:
            raw = info.path.read_bytes()
            before = parse_turtle((raw[len(BOM):] if raw.startswith(BOM) else raw).decode("utf-8"), info.base)[0]
        except Exception:
            return None
        _disk_tuples_cache[key] = before
        while len(_disk_tuples_cache) > 4:
            _disk_tuples_cache.popitem(last=False)
    return before


def _impact_of_draft(info: wsmod.FileInfo, entry: dict) -> dict:
    """What all unsaved changes of a file together affect, against the file on disk."""
    before = _saved_tuples(info, entry)
    if before is None:
        return {"breaks": [], "followUps": [], "notes": []}
    return _impact(info.id, before, entry["triples"], entry["scan"]["prefixes"])


def _changed_terms(info: wsmod.FileInfo, entry: dict, ops: list[dict]) -> list[dict]:
    """Each term the unsaved changes touch, as the saved file has it and as it is with the changes: for a
    side-by-side view. A term whose changes cancel out is left out."""
    before = _saved_tuples(info, entry)
    if before is None:
        return []
    subjects = list(dict.fromkeys(x for op in ops for x in (op.get("s"), op.get("to")) if x))
    prefixes = entry["scan"]["prefixes"]
    keep = set(subjects)
    old = own_statements([t for t in before if t[0] in keep or t[0].startswith("_:")])
    new = own_statements([t for t in entry["triples"] if t[0] in keep or t[0].startswith("_:")])
    out = []
    for s_ in subjects:
        a, b = old.get(s_, frozenset()), new.get(s_, frozenset())
        if a != b:
            out.append({"iri": s_, "display": display_term(s_, {**NS, **prefixes}),
                        "saved": [show_statement(k, prefixes) for k in sorted(a, key=repr)],
                        "changed": [show_statement(k, prefixes) for k in sorted(b, key=repr)]})
    return out


def draft_state(fid: str) -> dict:
    entry = load_file(fid)
    d = drafts.get(fid)
    prefixes = entry["scan"]["prefixes"]
    return {"impact": _impact_of_draft(entry["info"], entry) if d and d["ops"] else {"breaks": [], "followUps": [], "notes": []},
            "terms": _changed_terms(entry["info"], entry, d["ops"]) if d and d["ops"] else [],
            "file": fid, "rev": entry["rev"], "dirty": len(d["ops"]) if d else 0,
            "canUndo": bool(d and d["ops"]), "canRedo": bool(d and d["redo"]),
            "changes": [_describe_op(op, prefixes) for op in (d["ops"] if d else [])],
            "conflicts": [{**_describe_op(c["op"], prefixes), "reason": c["reason"]} for c in (d["conflicts"] if d else [])]}


def apply_ops_to_draft(info: wsmod.FileInfo, entry: dict, ops: list[dict], dry: bool = False) -> dict:
    """Apply edit operations to the file's unsaved draft (the file on disk changes only on Save). Caller holds lock."""
    fid, base = info.id, info.base
    steps = []                                      # the text before each operation: one undo step per operation
    try:
        result = editing.apply_ops(entry["text"], base, ops, lambda t: entry["triples"] if t is entry["text"] else parse_turtle(t, base)[0])
        if len(ops) > 1 and not dry:
            text = entry["text"]
            for op in ops[:-1]:
                text = editing.apply_op(text, base, op)[0]
                steps.append(text)
    except editing.EditError as err:
        raise ApiError(400 if err.code == "bad_request" else 422, err.code, err.detail) from err
    if dry:
        return {"file": fid, "rev": entry["rev"], "line": result["line"], "dryRun": True}
    d = drafts.get(fid)
    if d is None:
        d = drafts[fid] = {"base_rev": entry["disk_rev"], "ops": [], "redo": [], "text": entry["text"],
                            "version": 0, "conflicts": [], "history": []}
    d["history"].extend([entry["text"], *steps])
    del d["history"][:-HISTORY_LIMIT]
    d["ops"].extend(ops)
    d["redo"] = []
    d["text"] = result["text"]
    d["version"] += 1
    persist_draft(info, d)
    forget_file(fid)
    return {**draft_state(fid), "line": result["line"]}
