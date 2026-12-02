"""File storage and caches: where files live, how they are parsed and cached, unsaved drafts, and the active configuration."""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import threading

from fastapi import HTTPException, Request
from rdflib import Graph, Literal

from ontodesk.core.model import Model, term_key
from ontodesk.core.turtle_scan import scan_source
from ontodesk.core.vocabulary import NS, XSD_STRING_IRI
from ontodesk.editing import edits as editing
from ontodesk.settings import BASE_DIR
from ontodesk.versions import node_versions as nvmod
from ontodesk.versions import workspace as wsmod


UPLOAD_DIR = BASE_DIR / "uploads"
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_FILES_PER_VIEW = 10
FILE_ID_RE = re.compile(r"^[0-9a-f]{12}$")
lock = threading.RLock()
_file_cache: "OrderedDict[str, dict]" = OrderedDict()  # parsed files, LRU so memory stays bounded
_FILE_CACHE_SIZE = 16
_model_cache: "OrderedDict[tuple, Model]" = OrderedDict()
_MODEL_CACHE_SIZE = 8
_summary_cache: dict[str, tuple] = {}                   # fid -> (stamp, {triples, error})
drafts: dict[str, dict] = {}                           # fid -> unsaved operations + working text
BOM = b"\xef\xbb\xbf"
PREPARSE_LIMIT = 5 * 1024 * 1024
HISTORY_LIMIT = 50
WORKSPACE = wsmod.Workspace(None)
VERSIONS = wsmod.VersionStore(None)                     # earlier contents of workspace files
NODES = nvmod.NodeLog(None)                             # versions of single terms
# Folder holding the "actual" ontology files (typically a Git checkout). The workspace is where files are worked on;
# nothing there reaches this folder until the user exports a file. None: exporting is off, only download.
EXPORT_ROOT: Path | None = None
EXPORT_LABEL = ""
LOCAL_FILES = False                                     # may files be opened by their path on this machine
HOME: Path | None = None                                # the folder the app was started with: the first workspace; others live inside it
SETTINGS: dict = {}                                     # what `configure` was given, to open another workspace the same way
version_cache: "OrderedDict[tuple, dict]" = OrderedDict()   # (file id, version, rev) -> parsed statements, by subject and object
DRAFTS = wsmod.DraftStore(os.environ.get("ONTODESK_STATE_DIR") or Path.home() / ".local" / "state" / "ontodesk")


def configure(workspace: str | None = None, protect: list[str] | None = None, state_dir: str | None = None,
              export_dir: str | None = None, export_label: str | None = None, local_files: bool = False,
              home: bool = True) -> None:
    """Point the app at a workspace folder (a Git checkout of .ttl files). Uploads keep working.

    `local_files`: the app may open files by their path on this machine and write back to them on Export.
    Only for a server that runs on the user's own computer (the desktop app, or started by hand).

    `home`: this folder is where the app starts; False when switching to another of its workspaces."""
    global WORKSPACE, DRAFTS, VERSIONS, NODES, EXPORT_ROOT, EXPORT_LABEL, LOCAL_FILES, HOME, SETTINGS
    with lock:
        LOCAL_FILES = bool(local_files)
        EXPORT_ROOT = Path(export_dir).resolve() if export_dir and Path(export_dir).is_dir() else None
        EXPORT_LABEL = export_label or (str(EXPORT_ROOT) if EXPORT_ROOT else "")
        WORKSPACE = wsmod.Workspace(workspace, protect)
        if home:
            HOME = WORKSPACE.root
            SETTINGS = {"protect": list(protect or []), "state_dir": state_dir, "export_dir": export_dir,
                        "export_label": export_label, "local_files": local_files}
        VERSIONS = wsmod.VersionStore(WORKSPACE.root)
        NODES = nvmod.NodeLog(WORKSPACE.root)
        version_cache.clear()
        if state_dir:
            DRAFTS = wsmod.DraftStore(state_dir)
        _file_cache.clear()
        _model_cache.clear()
        _summary_cache.clear()
        drafts.clear()


class ApiError(Exception):
    def __init__(self, status: int, code: str, detail: str, **extra):
        super().__init__(detail)
        self.status, self.code, self.detail, self.extra = status, code, detail, extra


class UnsupportedRdf(Exception):
    pass


def _public_base(fid: str) -> str:
    return f"https://upload.local/{fid}/"


def clean_name(name: str) -> str:
    name = Path(name).name.strip() or "upload.ttl"
    return re.sub(r"[^\w.\- ()]+", "_", name)[:120]


def parse_turtle(text: str, base: str) -> tuple[list[tuple], str]:
    """Parse to plain tuples (see Model); returns (tuples, parser name). Oxigraph (Rust) is ~20x faster
    than rdflib; rdflib is the fallback for the odd file Oxigraph's stricter parser rejects."""
    try:
        import pyoxigraph as ox
    except ImportError:
        ox = None
    if ox is not None:
        try:
            out = []
            for qd in ox.parse(input=text.encode("utf-8"), format=ox.RdfFormat.TURTLE, base_iri=base):
                s_, p_, o_ = qd.subject, qd.predicate, qd.object
                try:
                    sk = "_:" + s_.value if isinstance(s_, ox.BlankNode) else s_.value
                    if isinstance(o_, ox.Literal):
                        lang = o_.language or ""
                        dt = "" if lang or o_.datatype.value == XSD_STRING_IRI else o_.datatype.value
                        out.append((sk, p_.value, None, (o_.value, lang, dt)))
                    else:
                        out.append((sk, p_.value, "_:" + o_.value if isinstance(o_, ox.BlankNode) else o_.value, None))
                except AttributeError as err:  # a quoted triple used as subject or object
                    raise UnsupportedRdf("RDF-star (quoted triples) is not supported.") from err
            return out, "oxigraph"
        except (SyntaxError, ValueError):
            pass  # try rdflib below; if it fails too, its error is reported
    g = Graph(bind_namespaces="none")
    g.parse(data=text, format="turtle", publicID=base)
    out = []
    for s_, p_, o_ in g:
        if isinstance(o_, Literal):
            lang = (o_.language or "").lower()
            dt = "" if lang or not o_.datatype or str(o_.datatype) == XSD_STRING_IRI else str(o_.datatype)
            out.append((term_key(s_), str(p_), None, (str(o_), lang, dt)))
        else:
            out.append((term_key(s_), str(p_), term_key(o_), None))
    return out, "rdflib"


def syntax_message(err: Exception) -> str:
    msg = " ".join(str(err).split())
    return msg[:500] + ("…" if len(msg) > 500 else "")


def meta_path(fid: str) -> Path:
    return UPLOAD_DIR / f"{fid}.json"


def ttl_path(fid: str) -> Path:
    return UPLOAD_DIR / f"{fid}.ttl"


def file_info(fid: str) -> wsmod.FileInfo:
    if not FILE_ID_RE.match(fid):
        raise HTTPException(400, "Invalid file id.")
    info = WORKSPACE.files().get(fid)
    if info is not None:
        return info
    if ttl_path(fid).exists():
        return wsmod.FileInfo(fid, "upload", ttl_path(fid), fid, _public_base(fid))
    raise HTTPException(404, f"No file with id {fid}.")


def check_id(fid: str) -> str:
    file_info(fid)
    return fid


def _rev(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def draft_of(info: wsmod.FileInfo) -> dict | None:
    """Unsaved operations for a workspace file (loaded from the state folder after a restart)."""
    if info.source != "workspace":
        return None
    d = drafts.get(info.id)
    if d is None:
        stored = DRAFTS.load(info.path)
        if stored and stored["ops"]:
            d = drafts[info.id] = {"base_rev": stored.get("base_rev"), "ops": stored["ops"], "redo": stored.get("redo") or [],
                                    "text": None, "version": 1, "conflicts": [], "history": []}
    return d


def persist_draft(info: wsmod.FileInfo, d: dict | None) -> None:
    if d and (d["ops"] or d["redo"]):
        DRAFTS.save(info.path, d["base_rev"], d["ops"], d["redo"])
    else:
        drafts.pop(info.id, None)
        DRAFTS.drop(info.path)


def replay_ops(text: str, base: str, ops: list[dict]) -> tuple[str, list[dict], list[dict]]:
    """Re-apply operations to (new) file content. Returns (text, operations kept, operations that no longer apply)."""
    kept, lost = [], []
    for op in ops:
        try:
            text = editing.apply_ops(text, base, [op], lambda t: parse_turtle(t, base)[0])["text"]
            kept.append(op)
        except editing.EditError as err:
            lost.append({"op": op, "reason": err.detail})
    return text, kept, lost


def load_file(fid: str) -> dict:
    info = file_info(fid)
    try:
        st = info.path.stat()
    except OSError as err:
        raise HTTPException(404, f"{info.name} is no longer on disk.") from err
    with lock:
        draft = draft_of(info)
        key = (st.st_mtime_ns, st.st_size, draft["version"] if draft else 0)
        entry = _file_cache.get(fid)
        if entry and entry["key"] == key:
            _file_cache.move_to_end(fid)
            return entry
    # bytes -> str without newline translation, so line numbers match the file
    raw = info.path.read_bytes()
    disk_rev = hashlib.sha256(raw).hexdigest()[:16]
    bom = raw.startswith(BOM)
    try:
        text = (raw[len(BOM):] if bom else raw).decode("utf-8")
    except UnicodeDecodeError as err:
        raise HTTPException(422, f"{info.name} is not UTF-8 text.") from err
    if draft:
        with lock:
            if draft["text"] is None or draft["base_rev"] != disk_rev:
                # first use after a restart, or the file changed on disk (git pull, another editor):
                # put the unsaved operations on top of what is on disk now
                text, kept, lost = replay_ops(text, info.base, draft["ops"])
                draft.update(text=text, ops=kept, base_rev=disk_rev, history=[], conflicts=draft["conflicts"] + lost)
                persist_draft(info, draft)
            else:
                text = draft["text"]
    try:
        triples, parser = parse_turtle(text, info.base)
    except Exception as err:
        raise HTTPException(422, f"{info.name} can't be opened: {syntax_message(err)}") from err
    scan = scan_source(text, info.base)
    if info.source == "upload":
        meta = json.loads(meta_path(fid).read_text(encoding="utf-8"))
    else:
        meta = {"id": fid, "name": info.name, "size": len(raw), "triples": len(set(triples)),
                "uploaded": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds")}
    entry = {"key": key, "info": info, "text": text, "meta": meta, "triples": triples, "scan": scan, "parser": parser,
             "rev": _rev(text), "disk_rev": disk_rev, "bom": bom,
             "dirty": len(draft["ops"]) if draft and fid in drafts else 0}
    with lock:
        _cache_file(fid, entry)
    return entry


def _cache_file(fid: str, entry: dict) -> None:
    _file_cache[fid] = entry
    _file_cache.move_to_end(fid)
    while len(_file_cache) > _FILE_CACHE_SIZE:
        _file_cache.popitem(last=False)


def is_writable(info: wsmod.FileInfo, entry: dict | None = None) -> tuple[bool, str | None]:
    if info.source == "upload":
        return False, "Uploaded files are read-only. To edit, run the app with a workspace folder and open the file from there."
    if WORKSPACE.config_error:
        return False, f"The workspace settings can't be read ({WORKSPACE.config_error}), so every file is protected until that is fixed."
    if info.protected:
        return False, "Protected by the workspace settings."
    if not os.access(info.path, os.W_OK) or not os.access(info.path.parent, os.W_OK):
        return False, "The file (or its folder) is not writable on disk."
    if entry is not None and entry["parser"] != "oxigraph":
        return False, "This file uses syntax only the fallback parser accepts, so it can be viewed but not edited here."
    return True, None


def file_summary(info: wsmod.FileInfo) -> dict:
    """List entry for a workspace file; parsing is cached per file state so listing stays cheap."""
    try:
        st = info.path.stat()
    except OSError:
        return {"id": info.id, "name": info.name, "size": 0, "triples": None, "uploaded": "", "error": "File is no longer on disk."}
    draft = drafts.get(info.id)
    stamp = (st.st_mtime_ns, st.st_size, draft["version"] if draft else 0)
    cached = _summary_cache.get(info.id)
    if cached and cached[0] == stamp:
        extra = cached[1]
    else:
        extra = {"triples": None, "error": None, "parser": None}
        if st.st_size <= PREPARSE_LIMIT or info.id in _file_cache:
            try:
                e = load_file(info.id)
                extra = {"triples": e["meta"]["triples"], "error": None, "parser": e["parser"], "rev": e["rev"]}
            except HTTPException as err:
                extra["error"] = str(err.detail)
        _summary_cache[info.id] = (stamp, extra)
    writable, reason = is_writable(info)
    if writable and extra["parser"] not in (None, "oxigraph"):
        writable, reason = is_writable(info, {"parser": extra["parser"]})
    if extra["error"]:
        writable, reason = False, "The file has errors and can't be opened."
    draft = draft_of(info)
    ver = VERSIONS.info(info.id)
    return {"version": ver["current"], "versions": sum(1 for v in ver["versions"] if v["n"] != ver["current"]),
            "deletable": not info.protected and not WORKSPACE.config_error,
            "id": info.id, "name": info.name, "size": st.st_size, "triples": extra["triples"],
            "uploaded": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds"),
            "source": "workspace", "path": info.name, "writable": writable, "readonlyReason": reason,
            "protected": info.protected, "generated": info.generated, "error": extra["error"], "rev": extra.get("rev"),
            "dirty": len(draft["ops"]) if draft else 0}


def store_upload(fid: str, name: str, text: str) -> dict:
    with lock:
        if ttl_path(fid).exists() and meta_path(fid).exists():
            meta = json.loads(meta_path(fid).read_text(encoding="utf-8"))
            return {**meta, "existing": True}
    try:
        triples, _ = parse_turtle(text, _public_base(fid))
    except Exception as err:  # rdflib raises BadSyntax and a few others
        raise HTTPException(400, f"Not valid Turtle: {syntax_message(err)}") from err
    if not triples:
        raise HTTPException(400, "The file parsed, but contains no triples.")
    meta = {
        "id": fid, "name": name, "size": len(text.encode("utf-8")), "triples": len(set(triples)),
        "uploaded": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with lock:
        ttl_path(fid).write_text(text, encoding="utf-8", newline="")
        meta_path(fid).write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return {**meta, "existing": False}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_file_ids(files: str) -> list[str]:
    ids: list[str] = []
    for fid in (f.strip() for f in files.split(",")):
        if fid and fid not in ids:
            ids.append(check_id(fid))
    if not ids:
        raise HTTPException(400, "Pass at least one file id, e.g. ?files=abc123def456.")
    if len(ids) > MAX_FILES_PER_VIEW:
        raise HTTPException(400, f"At most {MAX_FILES_PER_VIEW} files can be viewed together.")
    return ids


def get_model(ids: list[str]) -> Model:
    key = tuple(ids)
    entries = [load_file(fid) for fid in ids]     # cheap when cached; notices files that changed on disk
    stamps = tuple(e["key"] for e in entries)
    with lock:
        cached = _model_cache.get(key)
        if cached is not None and cached._stamps == stamps:
            _model_cache.move_to_end(key)
            return cached
    # a set, like an RDF graph: the same triple stated twice (or in two files) counts once
    if len(entries) == 1:
        merged = list(dict.fromkeys(entries[0]["triples"]))
    else:
        # blank nodes are local to a file: `_:x` in two files must stay two different nodes
        def local(i: int, triples: list[tuple]):
            tag = f"_:f{i}."
            for s_, p_, o_, lit in triples:
                yield (tag + s_[2:] if s_.startswith("_:") else s_, p_,
                       tag + o_[2:] if o_ is not None and o_.startswith("_:") else o_, lit)
        merged = list(dict.fromkeys(t for i, e in enumerate(entries) for t in local(i, e["triples"])))
    prefixes = dict(NS)
    for e in reversed(entries):  # the first file's prefixes win on conflict
        prefixes.update({p: ns for p, ns in e["scan"]["prefixes"].items() if ns})
    defined_in: dict[str, list[str]] = {}
    for fid, e in zip(ids, entries):
        for subj in e["scan"]["defined"]:
            defined_in.setdefault(subj, []).append(fid)
    files = []
    for fid, e in zip(ids, entries):
        writable, reason = is_writable(e["info"], e)
        files.append({"id": fid, "name": e["meta"]["name"], "rev": e["rev"], "source": e["info"].source,
                      "writable": writable, "readonlyReason": reason, "generated": e["info"].generated,
                      "dirty": e["dirty"]})
    model = Model(files, merged, prefixes, defined_in)
    model._stamps = stamps
    with lock:
        _model_cache[key] = model
        _model_cache.move_to_end(key)
        while len(_model_cache) > _MODEL_CACHE_SIZE:
            _model_cache.popitem(last=False)
    return model


def forget_file(fid: str) -> None:
    with lock:
        _file_cache.pop(fid, None)
        _summary_cache.pop(fid, None)
        for key in [k for k in _model_cache if fid in k]:
            del _model_cache[key]


def write_guard(request: Request) -> None:
    """Editing endpoints must only be callable by this app's own page, not by another web page that
    happens to be open in the same browser (the editor often runs on localhost without a login)."""
    if request.headers.get("x-ontodesk") != "1":
        raise ApiError(403, "forbidden", "Missing X-OntoDesk header.")
    origin = request.headers.get("origin")
    if origin and origin.split("://", 1)[-1] != request.headers.get("host", ""):
        raise ApiError(403, "forbidden", "Cross-site requests are not allowed.")
