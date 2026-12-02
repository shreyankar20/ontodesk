"""Read-only SPARQL queries on a graph model, with a time limit and a row limit."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
import re
import sys
import threading
import time

from fastapi import HTTPException
from rdflib.plugins.sparql import prepareQuery

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ontodesk.core.model import Model


_SPARQL_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="sparql")
SPARQL_TIMEOUT_S = 30
SPARQL_MAX_ROWS = 10_000
_UPDATE_RE = re.compile(r"^\s*(?:(?:#[^\n]*|(?:PREFIX|BASE)\b[^\n]*)\n\s*)*(INSERT|DELETE|LOAD|CLEAR|DROP|CREATE|ADD|MOVE|COPY|WITH)\b", re.I)
_PREFIX_NAME_RE = re.compile(r"^[A-Za-z][\w.\-]*$|^$")
_SPARQL_SLOTS = threading.BoundedSemaphore(2)  # = pool size: never queue queries behind running ones


class _QueryTimeout(BaseException):  # not Exception, so library "except Exception" blocks can't swallow it
    pass


def _order_vars(names: list[str], query: str) -> list[str]:
    """rdflib returns SELECT * variables in set order; use the order they first appear in the query."""
    body = re.sub(r"#[^\n]*", "", query)
    pos = {}
    for mm in re.finditer(r"[?$]([A-Za-z_][\w]*)", body):
        pos.setdefault(mm.group(1), mm.start())
    return sorted(names, key=lambda n: pos.get(n, 1 << 30)) if re.search(r"\bSELECT\s+(?:DISTINCT\s+|REDUCED\s+)?\*", body, re.I) else names


def _algebra_has(node, name: str, depth: int = 0) -> bool:
    if depth > 200:
        return False
    if getattr(node, "name", None) == name:
        return True
    if isinstance(node, dict):
        return any(_algebra_has(v, name, depth + 1) for v in node.values())
    if isinstance(node, (list, tuple)):
        return any(_algebra_has(v, name, depth + 1) for v in node)
    return False


def run_sparql(model: Model, query: str, limit: int) -> dict:
    if _UPDATE_RE.match(query):
        raise HTTPException(400, "Only read queries are allowed here (SELECT, ASK, CONSTRUCT, DESCRIBE).")
    init_ns = {p: ns for p, ns in model.prefixes.items() if ns and _PREFIX_NAME_RE.match(p)}
    try:
        prepared = prepareQuery(query, initNs=init_ns)
    except Exception as err:
        raise HTTPException(400, f"SPARQL syntax error: {' '.join(str(err).split())[:400]}") from err
    kind = prepared.algebra.name
    if kind not in ("SelectQuery", "AskQuery", "ConstructQuery", "DescribeQuery"):
        raise HTTPException(400, f"Unsupported query type: {kind}.")
    # SERVICE would make this server fetch arbitrary URLs (including internal ones): never allowed
    if _algebra_has(prepared.algebra, "ServiceGraphPattern"):
        raise HTTPException(400, "SERVICE (federated queries) is not allowed: queries run only against the open files.")
    if not _SPARQL_SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Other queries are still running. Try again in a moment.")
    deadline = time.monotonic() + SPARQL_TIMEOUT_S

    def execute() -> dict:
        # Python threads can't be killed, so a trace hook aborts the query from inside once the
        # deadline passes; otherwise a timed-out query would keep running and hold a worker.
        def tracer(frame, event, arg):
            if time.monotonic() > deadline:
                raise _QueryTimeout()
            return None
        sys.settrace(tracer)
        try:
            return _execute()
        finally:
            sys.settrace(None)
            _SPARQL_SLOTS.release()

    def _execute() -> dict:
        start = time.perf_counter()
        res = model.graph.query(prepared)
        if res.type == "ASK":
            return {"type": "ask", "value": bool(res.askAnswer), "ms": round((time.perf_counter() - start) * 1000)}
        if res.type == "SELECT":
            names = _order_vars([str(v) for v in res.vars], query)
            rows, truncated = [], False
            for row in res:
                if len(rows) >= limit:
                    truncated = True
                    break
                rows.append([model.cell(row[i]) for i in range(len(names))])
            return {"type": "select", "vars": names, "rows": rows, "truncated": truncated,
                    "ms": round((time.perf_counter() - start) * 1000)}
        triples, truncated = [], False
        for s, p, o in res.graph:
            if len(triples) >= limit:
                truncated = True
                break
            triples.append([model.cell(s), model.cell(p), model.cell(o)])
        return {"type": "graph", "vars": ["subject", "predicate", "object"], "rows": triples, "truncated": truncated,
                "ms": round((time.perf_counter() - start) * 1000)}

    try:
        future = _SPARQL_POOL.submit(execute)
    except Exception:
        _SPARQL_SLOTS.release()
        raise
    try:
        return future.result(timeout=SPARQL_TIMEOUT_S + 5)
    except (FutureTimeout, _QueryTimeout) as err:
        raise HTTPException(504, f"The query ran longer than {SPARQL_TIMEOUT_S} s. Add a LIMIT or narrow the pattern.") from err
    except HTTPException:
        raise
    except Exception as err:
        raise HTTPException(400, f"Query failed: {' '.join(str(err).split())[:400]}") from err
