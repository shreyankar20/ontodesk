"""Suggestions for master data: which columns of a source hold lists of values worth mapping to a class.

The scan looks at the first rows of each table. A column with few different values that repeat is a code list; a
column with a different value in every row is an identifier. Columns whose values are the same in several tables
are one list, fed from all of them. Columns that given SQL uses to filter, join or group are marked.

Nothing is loaded and nothing is written to the source. The scan runs in the background when the user starts it,
can be stopped, and its result is kept with the workspace until the next scan."""

from __future__ import annotations

import csv
import io
import json
import re
import threading
import uuid

from ontodesk.core import store
from ontodesk.core.store import ApiError, now_iso
from ontodesk.data import config, mappings, sources
from ontodesk.versions import workspace as wsmod

SAMPLE_ROWS = 100_000
MAX_VALUES = 5_000            # a list with more different values than this is not read value by value
MAX_TABLES = 400
SHOWN_VALUES = 8
_SKIP_TYPES = ("number", "date", "other")
_job = {"thread": None, "stop": False}
_lock = threading.Lock()


def _path():
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "Suggestions need a workspace.")
    return store.WORKSPACE.root / wsmod.VERSIONS_DIR / "suggestions.json"


def result() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "none"}
    if data.get("status") == "running" and not (_job["thread"] and _job["thread"].is_alive()):
        data["status"] = "stopped"                   # the app was closed while it ran
    return data


def _save(data: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(path, json.dumps(data, ensure_ascii=False).encode("utf-8"))


# ---------------------------------------------------------------- what given SQL filters, joins and groups by

_CLAUSE = re.compile(r"\b(WHERE|ON|HAVING|GROUP\s+BY|PARTITION\s+BY|QUALIFY)\b(.*?)(?=\b(?:WHERE|ON|HAVING|GROUP\s+BY|PARTITION\s+BY|QUALIFY|SELECT|FROM|JOIN|ORDER\s+BY|UNION|LIMIT)\b|;|$)", re.I | re.S)
_WORD = re.compile(r'"([^"]+)"|\b([A-Za-z_][\w$]*)\b')


def filter_columns(texts: list[str]) -> set[str]:
    """The names used where SQL filters, joins or groups, in upper case. By name only: which table is not worked out."""
    found: set[str] = set()
    for text in texts or []:
        text = re.sub(r"--[^\n]*|/\*.*?\*/", " ", text, flags=re.S)
        text = re.sub(r"'(?:[^']|'')*'", "''", text)                    # what is inside quotes is a value, not a name
        for m in _CLAUSE.finditer(text):
            for q, w in _WORD.findall(m.group(2)):
                found.add((q or w).upper())
    return found


# ---------------------------------------------------------------- one table

def _look(src: dict, table: str, sample: int) -> dict:
    cols = sources.columns(src, table)
    usable = [c for c in cols if c["type"] not in _SKIP_TYPES]
    if not usable:
        return {"rows": 0, "columns": []}
    prof = sources.profile(src, table, None, [c["name"] for c in usable], sample)
    rows = prof["rows"]
    out, listed = [], []
    for c in usable:
        n = prof["counts"].get(c["name"]) or 0
        kind = None
        if rows >= 20 and n >= 0.98 * rows:
            kind = "identifier"                      # a different value in (nearly) every row
        elif 2 <= n <= MAX_VALUES and n <= max(rows * 0.5, 1):
            kind = "list"
        if kind:
            out.append({**c, "distinct": int(n), "kind": kind})
            if kind == "list":
                listed.append(c["name"])
    values = sources.sample_values(src, table, listed, sample, MAX_VALUES) if listed else {}
    idents = [c["name"] for c in out if c["kind"] == "identifier"]
    looks = sources.sample_values(src, table, idents, 200, 200) if idents else {}        # a glance at a few rows: free text is no identifier
    kept = []
    for c in out:
        if c["kind"] == "identifier":
            vals = looks.get(c["name"]) or []
            if vals and sum(len(v) for v in vals) / len(vals) > 40:
                continue
        if c["kind"] == "list":
            vals = values.get(c["name"])
            if not vals or len(vals) < 2 or max(len(v) for v in vals) > 60:
                continue                             # too many after all, a constant, or free text
            c["values"], c["distinct"] = vals, len(vals)
        kept.append(c)
    return {"rows": rows, "sampled": bool(prof.get("sample")), "columns": kept}


# ---------------------------------------------------------------- putting columns with the same values together

def _same_list(a: dict, b: dict) -> bool:
    va, vb = a["set"], b["set"]
    small, big = (va, vb) if len(va) <= len(vb) else (vb, va)
    shared = len(small & big) / len(small)
    if a["name"].upper() == b["name"].upper():
        return shared >= 0.5
    # another name: only lists that say something by themselves (a handful of flags fits anywhere)
    wordy = sum(len(v) for v in small) / len(small) >= 2
    if len(small) >= 3 and wordy and len(small & big) / len(small | big) >= 0.9:
        return True                                  # the very same values
    return len(small) >= 5 and shared >= 0.8 and wordy


def _groups(tables: dict, used: set[str]) -> list[dict]:
    cols = [{"table": t, **c, "set": set(c["values"])} for t, info in tables.items() for c in info["columns"] if c["kind"] == "list"]
    parent = list(range(len(cols)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            if find(i) != find(j) and _same_list(cols[i], cols[j]):
                parent[find(j)] = find(i)
    grouped: dict[int, list[dict]] = {}
    for i, c in enumerate(cols):
        grouped.setdefault(find(i), []).append(c)
    out = []
    for members in grouped.values():
        values = set().union(*(m["set"] for m in members))
        names = sorted({m["name"] for m in members}, key=lambda n: (-sum(1 for m in members if m["name"] == n), n))
        tabs = sorted({m["table"] for m in members})
        in_sql = any(m["name"].upper() in used for m in members)
        why = [f"Same values in {len(tabs)} tables" if len(tabs) > 1 else f"In {len(members)} columns of one table" if len(members) > 1 else "Few values, repeated"]
        if in_sql:
            why.append("used in filters")
        out.append({"id": uuid.uuid4().hex[:8], "kind": "shared" if len(tabs) > 1 else "list", "name": names[0], "names": names,
                    "comment": next((m["comment"] for m in members if m.get("comment")), ""), "values": len(values), "sample": sorted(values)[:SHOWN_VALUES],
                    "tables": len(tabs), "usedInFilters": in_sql, "why": " · ".join(why),
                    "members": [{"table": m["table"], "column": m["name"], "values": m["distinct"]} for m in sorted(members, key=lambda m: (m["table"], m["name"]))]})
    for t, info in tables.items():
        for c in info["columns"]:
            if c["kind"] == "identifier":
                in_sql = c["name"].upper() in used
                out.append({"id": uuid.uuid4().hex[:8], "kind": "identifier", "name": c["name"], "names": [c["name"]], "comment": c.get("comment") or "",
                            "values": c["distinct"], "sample": [], "tables": 1, "usedInFilters": in_sql,
                            "why": "A different value in every row" + (" · used in filters" if in_sql else ""),
                            "members": [{"table": t, "column": c["name"], "values": c["distinct"]}]})
    # most useful first: lists that say something, the ones SQL filters on and that sit in several tables on top, the
    # shorter list before the longer; two-value flags and identifiers after
    rank = lambda g: (g["kind"] == "identifier", g["values"] <= 2, not g["usedInFilters"], -g["tables"], g["values"], g["name"])      # noqa: E731
    return sorted(out, key=rank)


# ---------------------------------------------------------------- the scan

def _run(sid: str, names: list[str], sample: int, used: set[str], state: dict) -> None:
    tables: dict[str, dict] = {}
    try:
        src = config.source(sid)
        for i, t in enumerate(names):
            if _job["stop"]:
                state["status"] = "stopped"
                break
            state.update({"current": t, "done": i})
            _save(state)
            try:
                tables[t] = _look(src, t, sample)
            except Exception as err:                 # one table that cannot be read does not end the scan
                state["skipped"].append({"table": t, "why": str(getattr(err, "detail", err)).splitlines()[0][:300]})
                continue
            state["groups"] = _groups(tables, used)  # what is known so far shows while the rest is read
        else:
            state["status"] = "done"
        state["done"] = len(tables) + len(state["skipped"])
    except Exception as err:
        state.update({"status": "failed", "error": str(getattr(err, "detail", err)).splitlines()[0][:300]})
    state.update({"current": None, "finished": now_iso(), "groups": _groups(tables, used),
                  "columns": sum(len(info["columns"]) for info in tables.values())})
    _save(state)


def start(sid: str, tables: list[str] | None, sample: int | None, sql: list[str] | None) -> dict:
    with _lock:
        if _job["thread"] and _job["thread"].is_alive():
            raise ApiError(409, "running", "A scan is running. Stop it first.")
        src = config.source(sid)
        names = list(dict.fromkeys(tables or [t["name"] for t in sources.tables(src)]))
        if not names:
            raise ApiError(400, "nothing", "This source has no tables to look at.")
        if len(names) > MAX_TABLES:
            raise ApiError(422, "too_many", f"That is {len(names):,} tables. Choose up to {MAX_TABLES} of them.")
        sample = max(1_000, min(int(sample or SAMPLE_ROWS), 1_000_000))
        used = filter_columns(sql or [])
        state = {"status": "running", "source": sid, "sourceName": src.get("name") or sid, "tables": names, "total": len(names), "done": 0, "current": names[0],
                 "sample": sample, "sqlNames": len(used), "started": now_iso(), "finished": None, "groups": [], "skipped": [], "columns": 0, "error": None}
        _save(state)
        _job["stop"] = False
        _job["thread"] = threading.Thread(target=_run, args=(sid, names, sample, used, state), daemon=True, name="ontodesk-suggest")
        _job["thread"].start()
        return state


def stop() -> dict:
    _job["stop"] = True
    t = _job["thread"]
    if t and t.is_alive():
        t.join(timeout=0.2)                          # the table being read is finished first
    return result()


def wait(timeout: float = 60) -> None:
    """For tests: until the scan is over."""
    t = _job["thread"]
    if t:
        t.join(timeout)


# ---------------------------------------------------------------- from ticked suggestions to mappings

def create(items: list[dict]) -> dict:
    """One mapping per item: the class it fills and the columns it reads. A table with several of the columns gets
    them all as key columns. Nothing is loaded."""
    state = result()
    sid = state.get("source")
    if not sid:
        raise ApiError(400, "nothing", "There are no suggestions. Run a scan first.")
    made = []
    for it in items or []:
        by_table: dict[str, list[str]] = {}
        for m in it.get("members") or []:
            by_table.setdefault(m["table"], []).append(m["column"])
        if not by_table:
            continue
        m = mappings.put(None, {"source": sid, "class": it.get("class"), "template": it.get("template") or "",
                                "inputs": [{"table": t, "keys": list(dict.fromkeys(cols)), "label": "", "columns": []} for t, cols in by_table.items()]})
        made.append({"id": m["id"], "name": m["name"], "class": m["class"]})
    if not made:
        raise ApiError(422, "bad_request", "Tick at least one suggestion and give it a class.")
    return {"created": made}


def as_csv() -> str:
    """The suggestions as a table: one line per column, with the list it belongs to."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["List", "Kind", "Different values", "Tables", "Used in filters", "Why", "Table", "Column", "Values in this column", "Comment", "First values"])
    kinds = {"shared": "Shared across tables", "list": "Code list", "identifier": "Identifier"}
    for g in result().get("groups") or []:
        for m in g["members"]:
            w.writerow([g["name"], kinds.get(g["kind"], g["kind"]), g["values"], g["tables"], "yes" if g["usedInFilters"] else "", g["why"],
                        m["table"], m["column"], m["values"], g["comment"], ", ".join(g["sample"])])
    return out.getvalue()
