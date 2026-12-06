"""Mappings: which table is which class, which column is which property. And loading the rows into the graph engine.

A mapping belongs to a workspace and is kept with it (`.ontodesk/mappings.json`): it refers to the classes and
properties of the ontology files there. It holds no data and no passwords, only the id of the source it reads.

Each mapping fills one named graph in the engine. A refresh builds the whole graph again and replaces it in one
step, so the data is never half old and half new."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import json
from pathlib import Path
import re
import time
import urllib.parse
import uuid

import pyoxigraph as ox

from ontodesk.core import store
from ontodesk.core.store import ApiError, lock, now_iso
from ontodesk.data import config, sources
from ontodesk.data import engine as engines
from ontodesk.versions import workspace as wsmod

DATA_GRAPH = "urn:ontodesk:data:"                 # + mapping id: the instances a mapping loaded
MODEL_GRAPH = "urn:ontodesk:model:"               # + file id: an ontology file of the workspace
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
RDFS_LABEL = "http://www.w3.org/2000/01/rdf-schema#label"
XSD = "http://www.w3.org/2001/XMLSchema#"
PREVIEW_ROWS = 20
_BAD_IRI = re.compile(r'[\x00-\x20<>"{}|\\^`]')


def _path() -> Path:
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "Mappings need a workspace.")
    return store.WORKSPACE.root / wsmod.VERSIONS_DIR / "mappings.json"


def all_mappings() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    _path().parent.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(_path(), json.dumps(data, indent=1, ensure_ascii=False).encode("utf-8"))


def get(mid: str) -> dict:
    m = all_mappings().get(mid)
    if m is None:
        raise ApiError(404, "no_mapping", "That mapping no longer exists.")
    return {**m, "id": mid}


def default_template(class_iri: str) -> str:
    """Where the instances of a class get their address: next to the class, one per key."""
    cut = max(class_iri.rfind("#"), class_iri.rfind("/"))
    return f"{class_iri[:cut].rstrip('#/')}/{class_iri[cut + 1:]}/{{key}}"


def _columns(raw) -> list[dict]:
    cols = []
    for c in raw or []:
        if not c.get("column") or not c.get("property"):
            continue
        if _BAD_IRI.search(c["property"]):
            raise ApiError(422, "bad_mapping", f"The property for column {c['column']} is not a valid name.")
        kind = "link" if c.get("kind") == "link" else "value"
        col = {"column": c["column"], "property": c["property"], "kind": kind}
        if kind == "link":
            col["template"] = (c.get("template") or "").strip()
            if "{key}" not in col["template"] or _BAD_IRI.search(col["template"].replace("{key}", "")):
                raise ApiError(422, "bad_mapping", f"Column {c['column']} links to another term: say where those live, as an address that contains {{key}}.")
        else:
            col["datatype"] = c.get("datatype") or ""
            col["lang"] = c.get("lang") or ""
        cols.append(col)
    return cols


def inputs_of(m: dict) -> list[dict]:
    """The tables a mapping reads. A mapping written before there could be several has the one table in itself."""
    return m.get("inputs") or [{k: m.get(k) for k in ("table", "query", "key", "label", "columns")}]


def where(m: dict) -> str:
    """The tables of a mapping, as said to a person."""
    return ", ".join(dict.fromkeys(i.get("table") or "a query" for i in inputs_of(m)))


def check(m: dict) -> dict:
    """A mapping as sent by the page, made complete; refuses what could not be loaded.

    A mapping fills one class from one or more tables of a source. Each table says for itself which column is
    the key and which columns become which property; rows with the same key are the same instance, whichever
    table they come from."""
    out = {k: m.get(k) for k in ("name", "source", "class", "template", "lastLoad")}
    if not out["class"] or _BAD_IRI.search(out["class"]):
        raise ApiError(422, "bad_mapping", "Choose the class the rows belong to.")
    if not out["source"]:
        raise ApiError(422, "bad_mapping", "Choose the data source.")
    inputs = []
    for raw in inputs_of(m):
        # one table can hold the values of a list in several columns: each is a key column
        keys = list(dict.fromkeys(k for k in (raw.get("keys") or [raw.get("key")]) if k))
        inp = {"table": raw.get("table") or "", "query": raw.get("query") or "", "key": keys[0] if keys else "", "keys": keys, "label": raw.get("label") or ""}
        if not inp["table"] and not inp["query"]:
            raise ApiError(422, "bad_mapping", "Choose a table.")
        if not inp["key"]:
            raise ApiError(422, "bad_mapping", f"Choose the column of {inp['table'] or 'the query'} that identifies a row (its key).")
        inp["columns"] = _columns(raw.get("columns"))
        inputs.append(inp)
    out["template"] = (out["template"] or default_template(out["class"])).strip()
    if "{key}" not in out["template"] or _BAD_IRI.search(out["template"].replace("{key}", "")):
        raise ApiError(422, "bad_mapping", "The address of a row must be a web address that contains {key}, for example https://example.org/Vendor/{key}.")
    out["inputs"] = inputs
    out.update(inputs[0])                            # the first table also at the top, where older readers look
    first = inputs[0]["table"] or "query"
    out["name"] = (out["name"] or "").strip() or f"{first}{f' +{len(inputs) - 1}' if len(inputs) > 1 else ''} → {out['class'].rsplit('#', 1)[-1].rsplit('/', 1)[-1]}"
    return out


def put(mid: str | None, m: dict) -> dict:
    with lock:
        data = all_mappings()
        mid = mid or uuid.uuid4().hex[:10]
        old = data.get(mid) or {}
        data[mid] = {**check(m), "lastLoad": old.get("lastLoad"), "paused": bool(old.get("paused")), **_source_facts(m.get("source"), old)}
        _save(data)
        return {**data[mid], "id": mid}


def _source_facts(sid: str | None, old: dict | None = None) -> dict:
    """The name and kind of a mapping's source, kept with the mapping. Connections live on one computer and mappings
    in the workspace folder, so on another computer this is all that says which source a mapping was made for."""
    found = config.sources().get(sid or "")
    if found:
        return {"sourceName": found.get("name") or "", "sourceType": found.get("type") or ""}
    old = old or {}
    return {"sourceName": old.get("sourceName") or "", "sourceType": old.get("sourceType") or ""}


def missing_sources() -> list[dict]:
    """Sources that mappings point at and this computer does not have, with how many mappings use each."""
    have = config.sources()
    out: dict[str, dict] = {}
    for m in all_mappings().values():
        sid = m.get("source") or ""
        if sid in have:
            continue
        row = out.setdefault(sid, {"id": sid, "name": m.get("sourceName") or "", "type": m.get("sourceType") or "", "count": 0})
        row["count"] += 1
        row["name"] = row["name"] or m.get("sourceName") or ""
    return sorted(out.values(), key=lambda r: -r["count"])


def repoint(old: str, new: str) -> dict:
    """Every mapping that used the source `old` now uses `new`. Nothing is loaded: the data in the engine stays as it is."""
    if new not in config.sources():
        raise ApiError(404, "no_source", "Choose one of the data sources of this computer.")
    with lock:
        data = all_mappings()
        n = 0
        for mm in data.values():
            if (mm.get("source") or "") == (old or ""):
                mm["source"] = new
                mm.update(_source_facts(new))
                n += 1
        if n:
            _save(data)
    return {"changed": n}


def drop(mid: str, engine=None) -> None:
    """Remove a mapping and the instances it loaded."""
    with lock:
        data = all_mappings()
        if data.pop(mid, None) is not None:
            _save(data)
    try:
        (engine or engines.current()).drop_graph(DATA_GRAPH + mid)
    except ApiError:
        pass                                        # the engine is not reachable right now: the graph stays until the next clear


# ---------------------------------------------------------------- rows -> statements

def _iri(template: str, key) -> str:
    return template.replace("{key}", urllib.parse.quote(str(key).strip(), safe=""))


def _lit(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r") + '"'


def _value(v, datatype: str, lang: str) -> str | None:
    """One cell as a literal. Without a stated kind of value, the kind follows what the source delivered."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        text, kind = ("true" if v else "false"), XSD + "boolean"
    elif isinstance(v, int):
        text, kind = str(v), XSD + "integer"
    elif isinstance(v, (float, Decimal)):
        text, kind = (format(v, "f") if isinstance(v, Decimal) else repr(v)), XSD + ("decimal" if isinstance(v, Decimal) else "double")
    elif isinstance(v, datetime):
        text, kind = v.isoformat(), XSD + "dateTime"
    elif isinstance(v, date):
        text, kind = v.isoformat(), XSD + "date"
    else:
        text, kind = str(v).strip(), ""
    if lang and not datatype and not kind:
        return _lit(text) + "@" + lang
    kind = datatype or kind
    return _lit(text) + (f"^^<{kind}>" if kind and kind != XSD + "string" else "")


def statements(m: dict, columns: list[str], rows: list[tuple], inp: dict | None = None, seen: set | None = None) -> tuple[list[str], dict]:
    """The rows of one table as N-Triples lines, with a count of what was read, written and left out.
    `seen` holds the instances other tables of the same mapping wrote already."""
    inp = inp or inputs_of(m)[0]
    if inp["key"] not in columns:
        raise ApiError(422, "bad_mapping", f"The key column {inp['key']} is not in the source (any more). Its columns are: {', '.join(columns)}.")
    at = {c: i for i, c in enumerate(columns)}
    missing = [c["column"] for c in inp["columns"] if c["column"] not in at] + ([inp["label"]] if inp.get("label") and inp["label"] not in at else [])
    lines, seen = [], set() if seen is None else seen
    stats = {"rows": 0, "written": 0, "noKey": 0, "duplicates": 0, "missingColumns": missing}
    for row in rows:
        stats["rows"] += 1
        key = row[at[inp["key"]]]
        if key is None or str(key).strip() == "":
            stats["noKey"] += 1
            continue
        s = f"<{_iri(m['template'], key)}>"
        if s in seen:
            stats["duplicates"] += 1                 # the same key again: its values are added to the same term
        else:
            seen.add(s)
            stats["written"] += 1
            lines.append(f"{s} <{RDF_TYPE}> <{m['class']}> .")
        if inp.get("label") and inp["label"] in at:
            lab = _value(row[at[inp["label"]]], XSD + "string", "")
            if lab:
                lines.append(f"{s} <{RDFS_LABEL}> {lab} .")
        for c in inp["columns"]:
            if c["column"] not in at:
                continue
            v = row[at[c["column"]]]
            if c["kind"] == "link":
                if v is not None and str(v).strip() != "":
                    lines.append(f"{s} <{c['property']}> <{_iri(c['template'], v)}> .")
            else:
                lit = _value(v, c.get("datatype") or "", c.get("lang") or "")
                if lit:
                    lines.append(f"{s} <{c['property']}> {lit} .")
    lines = list(dict.fromkeys(lines))
    stats["statements"] = len(lines)
    return lines, stats


def _expanded(m: dict) -> list[dict]:
    """The tables of a mapping as they are read: once per key column. The name column and the columns that become
    properties go with a table's first key column; a further key column only brings more values of the list."""
    out = []
    for inp in inputs_of(m):
        keys = inp.get("keys") or [inp["key"]]
        out.append({**inp, "key": keys[0]})
        out += [{"table": inp.get("table"), "query": inp.get("query"), "key": k, "label": "", "columns": [], "extra": True} for k in keys[1:]]
    return out


def _used(inp: dict) -> list[str]:
    """The columns of a table that the mapping needs. Only these are read."""
    return list(dict.fromkeys([inp["key"]] + ([inp["label"]] if inp.get("label") else []) + [c["column"] for c in inp["columns"]]))


def _read_all(m: dict, limit: int | None = None) -> tuple[list[str], dict, list[dict]]:
    """Every table of a mapping, read and turned into statements. Only the columns in use are asked for, and each
    different combination of their values once, so a column of a very large table arrives as its list of values."""
    src = config.source(m["source"])
    lines, seen, per = [], set(), []
    total = {"rows": 0, "written": 0, "noKey": 0, "duplicates": 0, "missingColumns": []}
    for inp in _expanded(m):
        cols, rows = sources.read(src, inp.get("table") or None, inp.get("query") or None, limit, _used(inp))
        got, stats = statements(m, cols, rows, inp, seen)
        lines += got
        for k in ("rows", "written", "noKey", "duplicates"):
            total[k] += stats[k]
        total["missingColumns"] += stats["missingColumns"]
        per.append({"table": (inp.get("table") or "a query") + (f" ({inp['key']})" if inp.get("extra") else ""), "rows": stats["rows"], "new": stats["written"], "columns": cols,
                    "sample": [[None if v is None else str(v) for v in r] for r in rows[:PREVIEW_ROWS]]})
    lines = list(dict.fromkeys(lines))
    total["statements"] = len(lines)
    return lines, total, per


def preview(m: dict) -> dict:
    """The first rows of a mapping as they would be loaded. Nothing is written."""
    m = check(m)
    lines, stats, per = _read_all(m, PREVIEW_ROWS)
    return {"columns": per[0]["columns"], "rows": per[0]["sample"], "statements": lines[:200], "stats": stats,
            "tables": [{k: p[k] for k in ("table", "rows", "new")} for p in per]}


def load(mid: str, engine=None) -> dict:
    """Read the whole source and replace the mapping's graph in the engine."""
    m = get(mid)
    engine = engine or engines.current()
    started = time.monotonic()
    try:
        lines, stats, per = _read_all(m)
        engine.put_graph(DATA_GRAPH + mid, ("\n".join(lines) + "\n").encode("utf-8") if lines else b"")
        result = {"when": now_iso(), "ok": True, "seconds": round(time.monotonic() - started, 1), **stats}
        if len(per) > 1:
            result["tables"] = [{k: p[k] for k in ("table", "rows", "new")} for p in per]
    except ApiError as err:
        result = {"when": now_iso(), "ok": False, "error": err.detail}
    with lock:
        data = all_mappings()
        if mid in data:
            data[mid]["lastLoad"] = result
            if result["ok"]:
                data[mid]["paused"] = False        # loading it again switches it back on
            _save(data)
    if not result["ok"]:
        raise ApiError(502, "load_failed", result["error"])
    return {**m, "lastLoad": result}


def unload(mid: str, engine=None) -> dict:
    """Remove what a mapping loaded and keep the mapping. It stays switched off (left out of "refresh all")
    until it is loaded again by itself."""
    m = get(mid)
    (engine or engines.current()).drop_graph(DATA_GRAPH + mid)
    with lock:
        data = all_mappings()
        if mid in data:
            data[mid]["lastLoad"] = {"when": now_iso(), "ok": True, "removed": True}
            data[mid]["paused"] = True
            _save(data)
            m = {**data[mid], "id": mid}
    return m


# ---------------------------------------------------------------- the model, and reading the data back

def sync_model(engine=None) -> dict:
    """Copy the ontology files of the workspace into the engine, one graph per file, so that queries there see the
    model and the data together. Graphs of files that are gone are removed."""
    engine = engine or engines.current()
    files = store.WORKSPACE.files(max_age=0)
    done = 0
    for info in files.values():
        try:
            triples = list(ox.parse(info.path.read_bytes(), format=ox.RdfFormat.TURTLE, base_iri=info.base))
        except (SyntaxError, ValueError, OSError):
            continue                                 # a file with errors is left out; the rest is still copied
        engine.put_graph(MODEL_GRAPH + info.id, ox.serialize(triples, format=ox.RdfFormat.N_TRIPLES))
        done += 1
    for g in engines.graphs(engine):
        if g.startswith(MODEL_GRAPH) and g[len(MODEL_GRAPH):] not in files:
            engine.drop_graph(g)
    return {"files": done}


def class_counts(engine=None) -> dict[str, int]:
    """How many instances the engine holds per class (loaded data only, not the ontology files)."""
    res = (engine or engines.current()).select(
        f'SELECT ?c (COUNT(DISTINCT ?s) AS ?n) WHERE {{ GRAPH ?g {{ ?s <{RDF_TYPE}> ?c }} FILTER(STRSTARTS(STR(?g), "{DATA_GRAPH}")) }} GROUP BY ?c')
    return {r[0]["value"]: int(r[1]["value"]) for r in res["rows"] if r[0]}


def instances(class_iri: str, limit: int = 50, offset: int = 0, search: str = "", engine=None) -> dict:
    if _BAD_IRI.search(class_iri):
        raise ApiError(400, "bad_request", "Not a valid class.")
    engine = engine or engines.current()
    scope = f'GRAPH ?g {{ ?s <{RDF_TYPE}> <{class_iri}> OPTIONAL {{ ?s <{RDFS_LABEL}> ?label }} }} FILTER(STRSTARTS(STR(?g), "{DATA_GRAPH}"))'
    if search.strip():
        needle = _lit(search.strip().lower())
        scope += f" FILTER(CONTAINS(LCASE(STR(?s)), {needle}) || CONTAINS(LCASE(STR(COALESCE(?label, \"\"))), {needle}))"
    total = int(engine.select(f"SELECT (COUNT(DISTINCT ?s) AS ?n) WHERE {{ {scope} }}")["rows"][0][0]["value"])
    res = engine.select(f"SELECT ?s (SAMPLE(?label) AS ?l) WHERE {{ {scope} }} GROUP BY ?s ORDER BY ?s LIMIT {int(limit)} OFFSET {int(offset)}")
    return {"total": total, "items": [{"iri": r[0]["value"], "label": r[1]["value"] if r[1] else ""} for r in res["rows"]]}


def instance(iri: str, engine=None) -> dict:
    """Everything the engine holds about one loaded instance, and where it was loaded from."""
    if _BAD_IRI.search(iri):
        raise ApiError(400, "bad_request", "Not a valid address.")
    res = (engine or engines.current()).select(
        f'SELECT DISTINCT ?g ?p ?o WHERE {{ GRAPH ?g {{ <{iri}> ?p ?o }} FILTER(STRSTARTS(STR(?g), "{DATA_GRAPH}")) }} ORDER BY ?p')
    seen, statements, graphs = set(), [], []
    for g, p_, o in res["rows"]:
        if g["value"] not in graphs:
            graphs.append(g["value"])
        key = (p_["value"], json.dumps(o, sort_keys=True))
        if key not in seen:                          # the same fact loaded by two mappings is shown once
            seen.add(key)
            statements.append({"p": p_["value"], "o": o})
    maps, names = all_mappings(), {k: v.get("name") or k for k, v in config.sources().items()}
    origin = []
    for g in graphs:
        m = maps.get(g[len(DATA_GRAPH):])
        if m:
            origin.append({"mapping": m["name"], "source": names.get(m.get("source"), "a source that was removed"), "table": where(m),
                           "key": inputs_of(m)[0].get("key"), "loaded": (m.get("lastLoad") or {}).get("when")})
    return {"iri": iri, "statements": statements, "origin": origin}
