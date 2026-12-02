"""Compares workspace files with the actual ontology files and remembers which content was last exchanged."""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import os
from pathlib import Path

from ontodesk.core import store
from ontodesk.core.display import display_term
from ontodesk.core.store import lock
from ontodesk.core.vocabulary import NS
from ontodesk.versions import workspace as wsmod
from ontodesk.versions.tracking import statements_in


def export_targets(name: str) -> list[Path]:
    """Files in the ontology folder with the same file name as the workspace file."""
    if store.EXPORT_ROOT is None:
        return []
    base = name.rsplit("/", 1)[-1]
    found = []
    for dirpath, dirnames, filenames in os.walk(store.EXPORT_ROOT, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in wsmod.SKIP_DIRS)
        if base in filenames:
            p = Path(dirpath) / base
            try:
                p.resolve().relative_to(store.EXPORT_ROOT)
            except (OSError, ValueError):
                continue
            if p.is_file() and not p.is_symlink():
                found.append(p)
        if len(found) >= 20:
            break
    return found


def _origin_file() -> Path:
    return store.WORKSPACE.root / wsmod.VERSIONS_DIR / "origins.json"


def _origins() -> dict:
    try:
        data = json.loads(_origin_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def origin_of(fid: str) -> Path | None:
    """The file on this machine a workspace file was opened from (or was told to export to), if any."""
    if store.WORKSPACE.root is None:
        return None
    path = _origins().get(fid)
    return Path(path) if path else None


def set_origin(fid: str, path: Path | None) -> None:
    data = _origins()
    if path is None:
        data.pop(fid, None)
    else:
        data[fid] = str(path)
    _origin_file().parent.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(_origin_file(), json.dumps(data, indent=1).encode("utf-8"))


def targets_of(info: wsmod.FileInfo) -> list[Path]:
    """The actual file(s) a workspace file is exchanged with: the file it was opened from when that is known,
    otherwise the files of the same name in the connected ontology folder."""
    origin = origin_of(info.id)
    if origin is not None:
        return [origin] if origin.is_file() else []
    return export_targets(info.name)


def target_key(p: Path) -> str:
    """How a target is named in the API and in what is remembered about it: its path inside the ontology
    folder, or its full path when it is somewhere else."""
    if store.EXPORT_ROOT is not None:
        try:
            return p.relative_to(store.EXPORT_ROOT).as_posix()
        except ValueError:
            pass
    return str(p)


def target_label(p: Path) -> str:
    """The target as shown to the user (inside a container the ontology folder has another name outside)."""
    key = target_key(p)
    return key if key == str(p) else f"{store.EXPORT_LABEL}/{key}"


def find_target(info: wsmod.FileInfo, key: str) -> Path | None:
    origin = origin_of(info.id)
    if origin is not None:
        return origin if target_key(origin) == key else None      # also when the file does not exist yet
    return next((p for p in export_targets(info.name) if target_key(p) == key), None)


_statement_cache: "OrderedDict[tuple, dict]" = OrderedDict()   # (path, mtime, size, base) -> each term's own statements


def file_statements(path: Path, base: str) -> dict:
    """Each term's own statements in a file on disk; kept for the last few files so looking at one term after
    another does not read and parse the file again each time."""
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size, base)
    with lock:
        hit = _statement_cache.get(key)
        if hit is not None:
            _statement_cache.move_to_end(key)
            return hit
    found = statements_in(base, path.read_bytes())
    with lock:
        _statement_cache[key] = found
        while len(_statement_cache) > 4:
            _statement_cache.popitem(last=False)
    return found


EXCHANGE_TERMS_SHOWN = 400
_hash_cache: dict[tuple, str] = {}             # (path, mtime, size) -> content hash


def _content_hash(path: Path) -> str | None:
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size)
    h = _hash_cache.get(key)
    if h is None:
        if len(_hash_cache) > 200:
            _hash_cache.clear()
        h = _hash_cache[key] = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    return h


def _sync_file() -> Path:
    return store.WORKSPACE.root / wsmod.VERSIONS_DIR / "sync.json"


def sync_load() -> dict:
    try:
        data = json.loads(_sync_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def sync_mark(fid: str, target: str, rev: str) -> None:
    """Remember the content at which a workspace file and its ontology file last agreed."""
    data = sync_load()
    if data.get(fid) != {"target": target, "rev": rev}:
        data[fid] = {"target": target, "rev": rev}
        _sync_file().parent.mkdir(parents=True, exist_ok=True)
        wsmod.atomic_write(_sync_file(), json.dumps(data, indent=1).encode("utf-8"))


def sync_state(info: wsmod.FileInfo, known: dict | None = None) -> dict:
    """How a workspace file stands against its ontology file:
    same | workspaceChanged (something to export) | ontologyChanged (an update is waiting) | bothChanged |
    differs (they differ and it is not known which side changed) | none (no ontology file, or several of that name)."""
    if store.WORKSPACE.root is None:
        return {"state": "none", "target": None}
    targets = targets_of(info)
    if len(targets) != 1:
        return {"state": "none", "target": None, "candidates": len(targets)}
    rel = target_key(targets[0])
    mine, theirs = _content_hash(info.path), _content_hash(targets[0])
    if mine is None or theirs is None:
        return {"state": "none", "target": rel}
    if mine == theirs:
        with lock:
            sync_mark(info.id, rel, mine)
        return {"state": "same", "target": rel}
    base = ((known if known is not None else sync_load()).get(info.id) or {})
    if base.get("target") != rel:
        return {"state": "differs", "target": rel}
    if base["rev"] == mine:
        return {"state": "ontologyChanged", "target": rel}
    if base["rev"] == theirs:
        return {"state": "workspaceChanged", "target": rel}
    return {"state": "bothChanged", "target": rel}


def compare_files(base: str, mine_path: Path, theirs_path: Path, prefixes: dict) -> dict:
    """How the workspace file (`mine`) differs from the ontology file (`theirs`), term by term."""
    if mine_path.read_bytes() == theirs_path.read_bytes():
        return {"identical": True, "sameStatements": True, "changed": 0, "onlyWorkspace": 0, "onlyOntology": 0, "terms": [], "more": 0}
    a, b = file_statements(mine_path, base), file_statements(theirs_path, base)
    only_a, only_b = set(a) - set(b), set(b) - set(a)
    changed = {k for k in set(a) & set(b) if a[k] != b[k]}
    pre = {**NS, **prefixes}
    terms = ([{"iri": k, "display": display_term(k, pre), "kind": "changed"} for k in sorted(changed)]
             + [{"iri": k, "display": display_term(k, pre), "kind": "onlyWorkspace"} for k in sorted(only_a)]
             + [{"iri": k, "display": display_term(k, pre), "kind": "onlyOntology"} for k in sorted(only_b)])
    return {"identical": False, "sameStatements": not terms, "changed": len(changed), "onlyWorkspace": len(only_a), "onlyOntology": len(only_b),
            "terms": terms[:EXCHANGE_TERMS_SHOWN], "more": max(0, len(terms) - EXCHANGE_TERMS_SHOWN)}
