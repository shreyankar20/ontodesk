"""Keeps the version history up to date: files entering the workspace, and what changed for each term."""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import os
from pathlib import Path

from fastapi import HTTPException

from ontodesk.core import store
from ontodesk.core.store import (
    ApiError, BOM, clean_name, FILE_ID_RE, file_info, forget_file, lock, meta_path, now_iso, parse_turtle,
    syntax_message, ttl_path, version_cache,
)
from ontodesk.versions import workspace as wsmod


def store_in_workspace(name: str, data: bytes, reason: str = "uploaded", when: str | None = None) -> dict:
    """Write an uploaded file into the workspace folder under its own name. A file of that name that is
    already there is replaced, and its previous content is kept as an earlier version."""
    if not name.lower().endswith(".ttl"):
        name += ".ttl"
    target = store.WORKSPACE.root / name
    fid = wsmod.workspace_id(name)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as err:
        raise HTTPException(400, "The file is not UTF-8 text.") from err
    try:
        triples, _ = parse_turtle(text, target.resolve().as_uri())
    except Exception as err:
        raise HTTPException(400, f"Not valid Turtle: {syntax_message(err)}") from err
    if not triples:
        raise HTTPException(400, "The file parsed, but contains no triples.")
    with lock:
        if target.is_symlink():
            raise HTTPException(400, f"{name} is a link to a file elsewhere and can't be replaced from the app.")
        replaced = False
        if target.is_file():
            info = store.WORKSPACE.files(max_age=0).get(fid)
            if store.WORKSPACE.config_error or (info is not None and info.protected):
                raise HTTPException(403, f"{name} is protected by the workspace settings and can't be replaced.")
            old = target.read_bytes()
            if old == data:
                v = store.VERSIONS.info(fid)
                return {"id": fid, "name": name, "size": len(data), "triples": len(set(triples)), "uploaded": now_iso(), "source": "workspace",
                        "existing": True, "replaced": False, "version": v["current"], "versions": sum(1 for x in v["versions"] if x["n"] != v["current"])}
            base = target.resolve().as_uri()
            track_file(fid, name, base, target)
            now_v = store.VERSIONS.add(fid, name, old, data, reason, when or now_iso())
            note_change(fid, base, old, data, reason, when or now_iso(), now_v)
            replaced = True
        try:
            wsmod.atomic_write(target, data)
        except OSError as err:
            raise HTTPException(500, f"Could not write {name} into the workspace folder: {err}") from err
        store.WORKSPACE.invalidate()
        forget_file(fid)
    v = store.VERSIONS.info(fid)
    return {"id": fid, "name": name, "size": len(data), "triples": len(set(triples)), "uploaded": now_iso(), "source": "workspace",
            "existing": False, "replaced": replaced, "version": v["current"], "versions": sum(1 for x in v["versions"] if x["n"] != v["current"])}


def migrate_uploads() -> int:
    """Move files that were uploaded before uploads went into the workspace. Oldest first, so several
    uploads of one name become that file's versions. A file already in the workspace is never overwritten
    by an old upload: the upload is kept as an earlier version of it instead."""
    if store.WORKSPACE.root is None or not store.UPLOAD_DIR.exists():
        return 0
    metas = []
    for mp in store.UPLOAD_DIR.glob("*.json"):
        try:
            m = json.loads(mp.read_text(encoding="utf-8"))
            if FILE_ID_RE.match(str(m.get("id", ""))) and ttl_path(m["id"]).exists():
                metas.append(m)
        except (OSError, ValueError):
            continue
    metas.sort(key=lambda m: m.get("uploaded", ""))
    done, created = 0, set()
    for m in metas:
        name = clean_name(m.get("name") or "upload.ttl")
        if not name.lower().endswith(".ttl"):
            name += ".ttl"
        try:
            data = ttl_path(m["id"]).read_bytes()
            target = store.WORKSPACE.root / name
            if target.is_file() and name not in created:
                if target.read_bytes() != data:
                    store.VERSIONS.add(wsmod.workspace_id(name), name, target.read_bytes(), data, "an earlier upload", m.get("uploaded") or now_iso(), make_current=False)
            else:
                store_in_workspace(name, data, when=m.get("uploaded"))
                created.add(name)
            keep = store.UPLOAD_DIR / "migrated"
            keep.mkdir(exist_ok=True)
            os.replace(ttl_path(m["id"]), keep / f"{m['id']}.ttl")
            os.replace(meta_path(m["id"]), keep / f"{m['id']}.json")
            done += 1
        except (OSError, HTTPException) as err:
            print(f"Could not move the earlier upload {name}: {getattr(err, 'detail', err)}")
    if done:
        store.WORKSPACE.invalidate()
    return done


def own_statements(tuples: list[tuple]) -> dict:
    """Each named term -> the set of its own statements (its properties and its relations to other terms)."""
    out: dict[str, list] = {}
    for s_, p_, o_, lit in tuples:
        out.setdefault(s_, []).append((p_, o_, lit))
    found = {}
    for node, items in out.items():
        if node.startswith("_:"):
            continue
        keys = set()
        for p_, o_, lit in items:
            if lit is not None:
                keys.add(("out", p_, "lit", lit))
            elif o_.startswith("_:"):
                keys.add(("out", p_, "blank", _blank_sig(o_, out)))
            else:
                keys.add(("out", p_, "iri", o_))
        found[node] = frozenset(keys)
    return found


def statements_in(base: str, raw: bytes | None) -> dict:
    if not raw:
        return {}
    try:
        text = (raw[len(BOM):] if raw.startswith(BOM) else raw).decode("utf-8")
        return own_statements(parse_turtle(text, base)[0])
    except Exception:
        return {}


def note_change(fid: str, base: str, old: bytes, new: bytes, reason: str, when: str, file_version: int) -> None:
    """The file's content went from `old` to `new`: update the versions of the terms that differ."""
    if old != new:
        store.NODES.record(fid, statements_in(base, old), statements_in(base, new), reason, when, file_version)


def track_file(fid: str, name: str, base: str, path: Path) -> None:
    """Bring the version records of a file up to date with the file as it is now. Called before any change and
    when its history is looked at. Two things can be behind: a file whose versions were recorded before terms
    had versions of their own (their history is rebuilt from the kept file versions), and a file that another
    program changed (that change becomes a version of the file and of the terms it touched)."""
    ver = store.VERSIONS.info(fid)
    if not ver["versions"]:
        return                                    # never replaced or saved: nothing to track yet
    if not store.NODES.exists(fid):
        prev = None
        for v in ver["versions"]:
            now = statements_in(base, store.VERSIONS.read(fid, v["n"]))
            if prev is not None:
                store.NODES.record(fid, prev, now, v.get("reason") or "uploaded", v.get("saved") or "", v["n"])
            prev = now
        last = ver["versions"][-1]["n"]
        if ver["current"] != last and any(v["n"] == ver["current"] for v in ver["versions"]):
            store.NODES.record(fid, prev, statements_in(base, store.VERSIONS.read(fid, ver["current"])), f"file switched to version {ver['current']}", now_iso(), ver["current"])
        store.NODES.touch(fid, ver["current"])
    try:
        disk = path.read_bytes()
    except OSError:
        return
    stored = store.VERSIONS.read(fid, ver["current"])
    store.VERSIONS.reconcile(fid, name, lambda: disk, now_iso())
    if stored is not None and stored != disk:
        note_change(fid, base, stored, disk, "changed outside the app", now_iso(), store.VERSIONS.info(fid)["current"])


def _blank_sig(key: str, out: dict, depth: int = 0) -> str:
    """A name for an anonymous node that is the same in two versions when its content is the same
    (blank node labels change on every read of a file)."""
    if depth > 8:
        return "deep"
    parts = sorted(f"{p}\x1f{'L' + repr(lit) if lit is not None else (_blank_sig(o, out, depth + 1) if o.startswith('_:') else o)}"
                   for p, o, lit in out.get(key, ()))
    return hashlib.sha256("\x1e".join(parts).encode("utf-8")).hexdigest()[:12]


def _indexed(tuples: list[tuple]) -> dict:
    out: dict[str, list] = {}
    inc: dict[str, list] = {}
    for s_, p_, o_, lit in tuples:
        out.setdefault(s_, []).append((p_, o_, lit))
        if o_ is not None:
            inc.setdefault(o_, []).append((s_, p_))
    return {"out": out, "inc": inc}


def _version_index(info: wsmod.FileInfo, n: int, rev: str) -> dict | None:
    key = (info.id, n, rev)
    with lock:
        hit = version_cache.get(key)
        if hit is not None:
            version_cache.move_to_end(key)
            return hit
    raw = store.VERSIONS.read(info.id, n)
    if raw is None:
        return None
    try:
        text = (raw[len(BOM):] if raw.startswith(BOM) else raw).decode("utf-8")
        idx = _indexed(parse_turtle(text, info.base)[0])
    except Exception:
        idx = {"out": {}, "inc": {}, "error": True}
    with lock:
        version_cache[key] = idx
        while len(version_cache) > 12:
            version_cache.popitem(last=False)
    return idx


def _statements_of(node: str, idx: dict) -> dict:
    """Everything a version says about one term, keyed so two versions can be compared:
    its own statements (properties and outgoing relations) and the statements of other terms that point at it."""
    out = idx["out"]
    found = {}
    for p_, o_, lit in out.get(node, ()):
        if lit is not None:
            found[("out", p_, "lit", lit)] = None
        elif o_.startswith("_:"):
            found[("out", p_, "blank", _blank_sig(o_, out))] = None
        else:
            found[("out", p_, "iri", o_)] = None
    for s_, p_ in idx["inc"].get(node, ()):
        if s_.startswith("_:"):
            found[("in", p_, "blank", _blank_sig(s_, out))] = None
        else:
            found[("in", p_, "iri", s_)] = None
    return found


def workspace_file(fid: str) -> wsmod.FileInfo:
    info = file_info(fid)
    if info.source != "workspace":
        raise ApiError(400, "no_versions", "Versions are kept for files in the workspace folder.")
    return info


_version_statements_cache: "OrderedDict[tuple, dict]" = OrderedDict()   # (file id, version, rev) -> each term's own statements
VERSION_TERMS_SHOWN = 400


def version_statements(info: wsmod.FileInfo, v: dict) -> dict:
    key = (info.id, v["n"], v["rev"])
    with lock:
        hit = _version_statements_cache.get(key)
        if hit is not None:
            _version_statements_cache.move_to_end(key)
            return hit
    found = statements_in(info.base, store.VERSIONS.read(info.id, v["n"]))
    with lock:
        _version_statements_cache[key] = found
        while len(_version_statements_cache) > 8:
            _version_statements_cache.popitem(last=False)
    return found
