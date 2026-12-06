"""Endpoints for instance data: the graph engine, the data sources, the mappings, and reading the data back."""

from __future__ import annotations

from pathlib import Path
import re
import time

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel

from ontodesk.core import store
from ontodesk.core.sparql import _UPDATE_RE, SPARQL_MAX_ROWS
from ontodesk.core.store import ApiError, clean_name, lock, write_guard
from ontodesk.core.vocabulary import NS
from ontodesk.data import config, export, mappings, r2rml, sources, suggest
from ontodesk.data import engine as engines
from ontodesk.versions.workspace import atomic_write

router = APIRouter()
MAX_SOURCE_FILE = 200 * 1024 * 1024


class Settings(BaseModel):
    settings: dict
    id: str | None = None


class MappingBody(BaseModel):
    mapping: dict


class ProfileBody(BaseModel):
    table: str | None = None
    query: str | None = None
    columns: list[str]
    sample: int | None = None


class R2rmlFile(BaseModel):
    file: str
    source: str


class FileBody(BaseModel):
    file: str = ""


class SaveBody(BaseModel):
    folder: str
    what: str = "data"
    file: str = ""
    replace: bool = False


class SuggestBody(BaseModel):
    source: str
    tables: list[str] | None = None
    sample: int | None = None
    sql: list[str] | None = None


class SuggestCreate(BaseModel):
    items: list[dict]


class SparqlBody(BaseModel):
    query: str
    limit: int = 1000


# ---------------------------------------------------------------- the graph engine

@router.get("/api/data/engine")
def engine_get() -> dict:
    from ontodesk.data import bundled
    s = config.engine_settings()
    kinds = [["builtin", "Built into the app"], ["fuseki", "Apache Jena Fuseki (SPARQL server)"]]
    out = {"settings": config.public({"kind": "builtin", **s}), "kinds": kinds}
    if bundled.available():
        kinds.insert(0, ["bundled", "Apache Jena Fuseki, included with the app"])
        state = bundled.status()
        out["bundled"] = state
        if s.get("kind") == "bundled" and state["state"] == "failed":
            out["note"] = f"The included Fuseki could not start: {state['error']}. The app's own store is used instead."
    return out


@router.put("/api/data/engine")
def engine_put(body: Settings, request: Request) -> dict:
    write_guard(request)
    if body.settings.get("kind") not in ("builtin", "fuseki", "bundled"):
        raise ApiError(422, "bad_request", "Unknown kind of graph engine.")
    return {"settings": config.public(config.set_engine(body.settings))}


@router.post("/api/data/engine/test")
def engine_test(body: Settings, request: Request) -> dict:
    """Try the settings as typed (with the stored password where the field was left empty). Saves nothing."""
    write_guard(request)
    return engines.from_settings(config.merge(config.engine_settings(), body.settings)).ping()


# ---------------------------------------------------------------- data sources

def _source_public(sid: str, s: dict) -> dict:
    out = config.public({**s, "id": sid})
    if out.get("type") == "file":
        out["file"] = Path(out.pop("path", "")).name
    return out


@router.get("/api/data/sources")
def sources_list() -> dict:
    return {"sources": sorted((_source_public(k, v) for k, v in config.sources().items()), key=lambda s: (s.get("name") or "").lower()),
            "localFiles": store.LOCAL_FILES}


def _check_source(s: dict) -> dict:
    if s.get("type") not in sources.TYPES:
        raise ApiError(422, "bad_request", "Choose the kind of source.")
    s = {k: (v.strip() if isinstance(v, str) and k not in config.SECRET_FIELDS else v) for k, v in s.items()}
    if not s.get("name"):
        raise ApiError(422, "bad_request", "Give the source a name.")
    return s


@router.post("/api/data/sources", status_code=201)
def source_create(body: Settings, request: Request) -> dict:
    write_guard(request)
    s = _check_source(body.settings)
    if s["type"] == "file":
        if not store.LOCAL_FILES:
            raise ApiError(400, "bad_request", "Upload the file instead: this app cannot read files by their path.")
        if not Path(s.get("path") or "").is_file():
            raise ApiError(404, "no_file", "That file is not there.")
    made = config.put_source(None, s)
    return _source_public(made["id"], made)


@router.put("/api/data/sources/{sid}")
def source_update(sid: str, body: Settings, request: Request) -> dict:
    write_guard(request)
    old = config.source(sid)
    s = _check_source({**body.settings, "type": old["type"]})
    if old["type"] == "file":
        s["path"] = old.get("path")                  # a file source keeps its file; choosing another one makes a new source
    made = config.put_source(sid, s)
    return _source_public(sid, made)


@router.post("/api/data/sources/file", status_code=201)
async def source_upload(request: Request, file: UploadFile = File(...), name: str = Form("")) -> dict:
    """A CSV or Excel file as a data source: kept in the app's private folder (not in the workspace)."""
    write_guard(request)
    fname = clean_name(file.filename or "data.csv")
    if not re.search(r"\.(csv|tsv|txt|xlsx|xlsm)$", fname, re.I):
        raise ApiError(415, "bad_file", "Use a CSV or Excel (.xlsx) file.")
    data = await file.read(MAX_SOURCE_FILE + 1)
    if len(data) > MAX_SOURCE_FILE:
        raise ApiError(413, "too_large", "The file is larger than 200 MB.")
    made = config.put_source(None, {"type": "file", "name": name.strip() or fname})
    folder = sources.files_dir() / made["id"]
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write(folder / fname, data)
    made = config.put_source(made["id"], {**made, "path": str(folder / fname)})
    return _source_public(made["id"], made)


@router.delete("/api/data/sources/{sid}", status_code=204)
def source_delete(sid: str, request: Request) -> None:
    write_guard(request)
    used = [m["name"] for m in mappings.all_mappings().values() if m.get("source") == sid] if store.WORKSPACE.root else []
    if used:
        raise ApiError(409, "in_use", f"This source is used by the mapping {used[0]}" + (f" and {len(used) - 1} more" if len(used) > 1 else "") + ". Delete the mappings first.")
    src = config.source(sid)
    config.drop_source(sid)
    if src.get("type") == "file" and str(src.get("path") or "").startswith(str(sources.files_dir())):
        Path(src["path"]).unlink(missing_ok=True)


@router.post("/api/data/sources/test")
def source_test(body: Settings, request: Request) -> dict:
    """Try a connection as typed (with stored secrets where a field was left empty). Saves nothing."""
    write_guard(request)
    old = config.source(body.id) if body.id else {}
    return sources.test(config.merge(old, {**old, **body.settings}))


@router.get("/api/data/sources/{sid}/tables")
def source_tables(sid: str) -> dict:
    return {"tables": sources.tables(config.source(sid))}


@router.get("/api/data/sources/{sid}/preview")
def source_preview(sid: str, table: str | None = Query(None), query: str | None = Query(None)) -> dict:
    cols, rows = sources.read(config.source(sid), table, query, sources.PREVIEW_ROWS)
    return {"columns": cols, "rows": [[None if v is None else str(v) for v in r] for r in rows]}


@router.post("/api/data/sources/{sid}/profile")
def source_profile(sid: str, body: ProfileBody, request: Request) -> dict:
    """How many rows a table has and how many different values each of the given columns has: in the first
    `sample` rows (quick, done when a table is chosen) or in the whole table (when asked for)."""
    write_guard(request)
    return sources.profile(config.source(sid), body.table or None, body.query or None, body.columns, max(1, min(body.sample, 1_000_000)) if body.sample else None)


# ---------------------------------------------------------------- mappings and loading

def _mapping_public(mid: str, m: dict, names: dict) -> dict:
    here = m.get("source") in names
    return {**m, "id": mid, "inputs": mappings.inputs_of(m), "where": mappings.where(m), "sourceMissing": not here,
            "sourceName": names[m["source"]] if here else (m.get("sourceName") or "a data source"), "graph": mappings.DATA_GRAPH + mid}


@router.get("/api/data/mappings")
def mappings_list() -> dict:
    names = {k: v.get("name") or k for k, v in config.sources().items()}
    return {"mappings": sorted((_mapping_public(k, v, names) for k, v in mappings.all_mappings().items()), key=lambda m: m["name"].lower()),
            "missing": mappings.missing_sources()}


class RepointBody(BaseModel):
    old: str = ""
    new: str


@router.post("/api/data/mappings/source")
def mappings_source(body: RepointBody, request: Request) -> dict:
    """Mappings made for a source this computer does not have are pointed at one it has."""
    write_guard(request)
    return mappings.repoint(body.old, body.new)


@router.post("/api/data/mappings", status_code=201)
def mapping_create(body: MappingBody, request: Request) -> dict:
    write_guard(request)
    return mappings.put(None, body.mapping)


@router.put("/api/data/mappings/{mid}")
def mapping_update(mid: str, body: MappingBody, request: Request) -> dict:
    write_guard(request)
    mappings.get(mid)
    return mappings.put(mid, body.mapping)


@router.delete("/api/data/mappings/{mid}", status_code=204)
def mapping_delete(mid: str, request: Request) -> None:
    write_guard(request)
    mappings.drop(mid)


@router.get("/api/data/mappings/r2rml")
def mappings_r2rml() -> Response:
    """Every mapping as R2RML, the standard other tools read."""
    return Response(r2rml.export(), media_type="text/turtle; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="mappings.r2rml.ttl"'})


@router.post("/api/data/mappings/r2rml", status_code=201)
async def mappings_r2rml_import(request: Request, file: UploadFile = File(...), source: str = Form(...)) -> dict:
    """Make mappings from an R2RML file. They read the data source that is named."""
    write_guard(request)
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise ApiError(413, "too_large", "The file is larger than 5 MB.")
    return r2rml.bring_in(data.decode("utf-8-sig", "replace"), source)


def _open_file_text(fid: str) -> tuple[str, str]:
    info = store.file_info(fid)
    try:
        return info.name, info.path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as err:
        raise ApiError(404, "no_file", f"{info.name} is no longer on disk.") from err


@router.get("/api/data/mappings/r2rml/check")
def mappings_r2rml_check(file: str = Query(...)) -> dict:
    """How many mappings an open file would give, if it is an R2RML file."""
    name, text = _open_file_text(file)
    try:
        made, notes = r2rml.read(text)
    except ApiError:
        return {"file": file, "name": name, "mappings": 0, "notes": []}
    return {"file": file, "name": name, "mappings": len(made), "notes": notes}


@router.post("/api/data/mappings/r2rml/file", status_code=201)
def mappings_r2rml_from_file(body: R2rmlFile, request: Request) -> dict:
    """Make mappings from an R2RML file that is open in the workspace."""
    write_guard(request)
    return r2rml.bring_in(_open_file_text(body.file)[1], body.source)


@router.post("/api/data/mappings/preview")
def mapping_preview(body: MappingBody, request: Request) -> dict:
    write_guard(request)
    return mappings.preview(body.mapping)


@router.post("/api/data/mappings/{mid}/load")
def mapping_load(mid: str, request: Request) -> dict:
    write_guard(request)
    engine = engines.current()
    mappings.sync_model(engine)                      # queries in the engine should see the model as it is now
    return mappings.load(mid, engine)


@router.post("/api/data/mappings/{mid}/unload")
def mapping_unload(mid: str, request: Request) -> dict:
    """Remove the instances a mapping loaded; the mapping itself stays."""
    write_guard(request)
    return mappings.unload(mid)


@router.post("/api/data/refresh")
def refresh_all(request: Request) -> dict:
    """Load every mapping again. One that fails is reported and does not stop the others."""
    write_guard(request)
    engine = engines.current()
    model = mappings.sync_model(engine)
    done, failed, skipped = [], [], []
    for mid, m in mappings.all_mappings().items():
        if m.get("paused"):                         # its data was removed on purpose: only loading it by itself brings it back
            skipped.append({"id": mid, "name": m["name"]})
            continue
        try:
            done.append({"id": mid, "name": m["name"], **mappings.load(mid, engine)["lastLoad"]})
        except ApiError as err:
            failed.append({"id": mid, "name": m["name"], "error": err.detail})
    return {"model": model, "loaded": done, "failed": failed, "skipped": skipped}


@router.post("/api/data/model/sync")
def model_sync(request: Request) -> dict:
    write_guard(request)
    return mappings.sync_model()


# ---------------------------------------------------------------- the data as a file next to the model

@router.get("/api/data/export")
def export_plan() -> dict:
    """The data files that can be written: one per ontology file with loaded data for its classes."""
    return {"files": [{k: v for k, v in f.items() if not k.startswith("_")} for f in export.plan()]}


@router.post("/api/data/export")
def export_write(body: FileBody, request: Request) -> dict:
    """Write one data file next to the actual model file."""
    write_guard(request)
    return export.write(body.file)


@router.post("/api/data/export/save")
def export_save(body: SaveBody, request: Request) -> dict:
    """Write the data file or the R2RML mappings into a folder on this computer."""
    write_guard(request)
    if not store.LOCAL_FILES:
        raise ApiError(403, "no_local_files", "This app was not started with access to files on this machine.")
    return export.save(body.folder, body.what, body.file, body.replace)


@router.get("/api/data/export/download")
def export_download(file: str = Query("")) -> Response:
    made = export.build(file)
    return Response(made["text"], media_type="text/turtle; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{made["name"]}"'})


# ---------------------------------------------------------------- suggestions for master data

@router.get("/api/data/suggest")
def suggest_get() -> dict:
    """The scan: how far it is, and what it suggests so far."""
    return suggest.result()


@router.post("/api/data/suggest", status_code=202)
def suggest_start(body: SuggestBody, request: Request) -> dict:
    """Look the tables of a source over for lists of values. Runs in the background; reads only, loads nothing."""
    write_guard(request)
    return suggest.start(body.source, body.tables, body.sample, body.sql)


@router.post("/api/data/suggest/stop")
def suggest_stop(request: Request) -> dict:
    write_guard(request)
    return suggest.stop()


@router.post("/api/data/suggest/create", status_code=201)
def suggest_create(body: SuggestCreate, request: Request) -> dict:
    """Mappings from the ticked suggestions. Nothing is loaded."""
    write_guard(request)
    return suggest.create(body.items)


@router.get("/api/data/suggest/download")
def suggest_download() -> Response:
    return Response("\ufeff" + suggest.as_csv(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="master-data-suggestions.csv"'})


# ---------------------------------------------------------------- reading the data back

@router.get("/api/data/summary")
def summary() -> dict:
    """What the engine holds per class. Never fails: an engine that is not set up or not reachable gives an empty answer."""
    if store.WORKSPACE.root is None:
        return {"available": False, "counts": {}, "mapped": {}}
    maps = mappings.all_mappings()
    mapped: dict[str, list] = {}
    for mid, m in maps.items():
        mapped.setdefault(m["class"], []).append({"id": mid, "name": m["name"], "lastLoad": m.get("lastLoad")})
    if not maps:
        return {"available": True, "counts": {}, "mapped": {}}
    try:
        return {"available": True, "counts": mappings.class_counts(), "mapped": mapped}
    except ApiError as err:
        return {"available": False, "error": err.detail, "counts": {}, "mapped": mapped}


@router.get("/api/data/instances")
def instances(cls: str = Query(..., alias="class"), limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0), q: str = Query("")) -> dict:
    return mappings.instances(cls, limit, offset, q)


@router.get("/api/data/instance")
def instance(iri: str = Query(...)) -> dict:
    return mappings.instance(iri)


@router.get("/api/data/shacl")
def data_shacl(files: str = Query(..., description="Comma-separated file ids")) -> dict:
    """The loaded instances checked against the SHACL shapes of the open files."""
    from ontodesk.core.store import get_model, parse_file_ids
    from ontodesk.data import shacl
    if store.WORKSPACE.root is None or not mappings.all_mappings():
        return {"shapes": 0, "instances": 0, "count": 0, "items": [], "by": None}
    return shacl.validate(get_model(parse_file_ids(files)))


@router.post("/api/data/sparql")
def data_sparql(body: SparqlBody) -> dict:
    """A read query against the engine: the model and the loaded data together."""
    if _UPDATE_RE.match(body.query):
        raise ApiError(400, "bad_request", "Only read queries are allowed here (SELECT, ASK, CONSTRUCT, DESCRIBE).")
    limit = max(1, min(body.limit, SPARQL_MAX_ROWS))
    with lock:
        prefixes = {}
        for f in store.WORKSPACE.files().values():
            try:
                prefixes.update(store.load_file(f.id)["scan"]["prefixes"])
            except Exception:                        # a file with errors has no prefixes to offer
                continue
    declared = set(re.findall(r"(?im)^\s*PREFIX\s+([\w.\-]*):", body.query))
    head = "".join(f"PREFIX {p}: <{ns}>\n" for p, ns in prefixes.items() if ns and p not in declared and re.match(r"^[A-Za-z][\w.\-]*$|^$", p))
    started = time.perf_counter()
    res = engines.current().select(head + body.query)
    ms = round((time.perf_counter() - started) * 1000)
    kind = (re.search(r"(?im)^\s*(SELECT|ASK|CONSTRUCT|DESCRIBE)\b", re.sub(r"(?im)^\s*(PREFIX|BASE)\b[^\n]*$", "", body.query)) or [None, "SELECT"])[1].upper()
    if kind == "ASK":
        return {"type": "ask", "value": res["rows"][0][0]["value"] == "true", "ms": ms}
    by_length = sorted(((ns, p) for p, ns in {**NS, **prefixes}.items() if ns), key=lambda x: -len(x[0]))

    def short(iri: str) -> str:
        for ns, pfx in by_length:
            if iri.startswith(ns) and len(iri) > len(ns):
                return f"{pfx}:{iri[len(ns):]}"
        return f"<{iri}>"

    def cell(t):                                     # the same shape the query tab gets for the open files
        if t is None:
            return None
        if t["type"] == "literal":
            return {"t": "lit", "v": t["value"], "lang": t.get("lang", ""), "dt": short(t["datatype"]) if t.get("datatype") else ""}
        return {"t": "bnode" if t["type"] == "bnode" else "uri", "v": t["value"], "d": "_:" + t["value"] if t["type"] == "bnode" else short(t["value"])}

    rows = res["rows"]
    return {"type": "graph" if kind in ("CONSTRUCT", "DESCRIBE") else "select", "vars": res["vars"], "rows": [[cell(c) for c in r] for r in rows[:limit]],
            "truncated": len(rows) > limit, "ms": ms}
