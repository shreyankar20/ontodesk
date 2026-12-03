"""The graph engine that holds instance data: a SPARQL server such as Apache Jena Fuseki, or a store inside the app.

Both are used through the same few operations (replace a named graph, drop it, run a read query), and those map
onto the standard SPARQL protocols. Nothing else in the app knows which engine it talks to."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

import pyoxigraph as ox

from ontodesk.core import store
from ontodesk.core.store import ApiError
from ontodesk.data import config

TIMEOUT_S = 60
_GRAPH_RE = re.compile(r"\b(GRAPH|FROM)\b", re.I)
UNION = "urn:x-arq:UnionGraph"          # Jena's name for "all named graphs together"; used as the default graph for queries


class EngineError(ApiError):
    def __init__(self, detail: str, status: int = 502):
        super().__init__(status, "engine", detail)


def _term(t) -> dict | None:
    if t is None:
        return None
    if isinstance(t, ox.NamedNode):
        return {"type": "uri", "value": t.value}
    if isinstance(t, ox.BlankNode):
        return {"type": "bnode", "value": t.value}
    out = {"type": "literal", "value": t.value}
    if t.language:
        out["lang"] = t.language
    elif t.datatype is not None and t.datatype.value != "http://www.w3.org/2001/XMLSchema#string":
        out["datatype"] = t.datatype.value
    return out


class BuiltinEngine:
    """A store on disk inside the app: nothing to install or start."""

    kind = "builtin"
    _stores: dict[str, ox.Store] = {}
    _guard = threading.Lock()

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def _store(self) -> ox.Store:
        key = str(self.folder)
        with self._guard:
            if key not in self._stores:
                self.folder.mkdir(parents=True, exist_ok=True)
                self._stores[key] = ox.Store(key)
            return self._stores[key]

    def ping(self) -> dict:
        s = self._store()
        return {"ok": True, "detail": f"The built-in store holds {len(s):,} statements."}

    def put_graph(self, graph: str, ntriples: bytes) -> None:
        s, g = self._store(), ox.NamedNode(graph)
        s.remove_graph(g)
        if ntriples.strip():
            s.bulk_load(ntriples, format=ox.RdfFormat.N_TRIPLES, to_graph=g)

    def drop_graph(self, graph: str) -> None:
        self._store().remove_graph(ox.NamedNode(graph))

    def select(self, query: str) -> dict:
        try:
            res = self._store().query(query, use_default_graph_as_union=True)
        except (SyntaxError, ValueError, OSError) as err:
            raise EngineError(f"The query could not be run: {err}", 400) from err
        if isinstance(res, ox.QueryBoolean):
            return {"vars": ["result"], "rows": [[{"type": "literal", "value": "true" if bool(res) else "false"}]]}
        if isinstance(res, ox.QueryTriples):
            return {"vars": ["subject", "predicate", "object"], "rows": [[_term(t.subject), _term(t.predicate), _term(t.object)] for t in res]}
        names = [v.value for v in res.variables]
        return {"vars": names, "rows": [[_term(sol[n]) for n in names] for sol in res]}


class HttpEngine:
    """A SPARQL server reached over HTTP (Apache Jena Fuseki and others that follow the same protocols)."""

    kind = "fuseki"

    def __init__(self, url: str, dataset: str, user: str = "", password: str = ""):
        self.base = url.rstrip("/")
        self.dataset = dataset.strip("/")
        self.user, self.password = user, password

    def _call(self, method: str, path: str, body: bytes | None = None, headers: dict | None = None) -> bytes:
        req = urllib.request.Request(self.base + path, data=body, method=method, headers=headers or {})
        if self.user:
            req.add_header("Authorization", "Basic " + base64.b64encode(f"{self.user}:{self.password}".encode()).decode())
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:
                return res.read()
        except urllib.error.HTTPError as err:
            text = err.read().decode("utf-8", "replace").strip().splitlines()
            why = text[0][:300] if text else err.reason
            if err.code in (401, 403):
                raise EngineError("The graph engine refused the user name or password.", 401) from err
            if err.code == 404:
                raise EngineError(f"The graph engine has no dataset called {self.dataset}.", 404) from err
            raise EngineError(f"The graph engine answered {err.code}: {why}", 400 if err.code == 400 else 502) from err
        except (urllib.error.URLError, OSError) as err:
            raise EngineError(f"The graph engine at {self.base} could not be reached: {getattr(err, 'reason', err)}") from err

    def ping(self) -> dict:
        """Reach the server, make sure the dataset is there (creating it when the server allows), and count."""
        self._call("GET", "/$/ping")
        try:
            self._call("GET", f"/{self.dataset}/query?query=" + urllib.parse.quote("ASK {}"), headers={"Accept": "application/sparql-results+json"})
            made = False
        except EngineError as err:
            if err.status != 404:
                raise
            self._call("POST", "/$/datasets", urllib.parse.urlencode({"dbName": self.dataset, "dbType": "tdb2"}).encode(),
                       {"Content-Type": "application/x-www-form-urlencoded"})
            made = True
        n = self.select("SELECT (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } }")["rows"][0][0]["value"]
        return {"ok": True, "detail": (f"Created the dataset {self.dataset}. " if made else "") + f"Connected: {int(n):,} statements in {self.dataset}."}

    def shacl(self, shapes: bytes) -> bytes | None:
        """Have the server validate everything it holds against the shapes (Turtle). The report comes back as
        Turtle; None when the server does not offer its SHACL service for this dataset."""
        req = urllib.request.Request(f"{self.base}/{self.dataset}/shacl?graph=union", data=shapes, method="POST",
                                     headers={"Content-Type": "text/turtle; charset=utf-8", "Accept": "text/turtle"})
        if self.user:
            req.add_header("Authorization", "Basic " + base64.b64encode(f"{self.user}:{self.password}".encode()).decode())
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:
                return res.read()
        except urllib.error.HTTPError as err:
            if err.code in (404, 405):               # the dataset was set up without the service
                return None
            text = err.read().decode("utf-8", "replace").strip().splitlines()
            raise EngineError(f"The graph engine could not validate: {text[0][:300] if text else err.reason}") from err
        except (urllib.error.URLError, OSError) as err:
            raise EngineError(f"The graph engine at {self.base} could not be reached: {getattr(err, 'reason', err)}") from err

    def _graph(self, graph: str) -> str:
        return f"/{self.dataset}/data?graph=" + urllib.parse.quote(graph, safe="")

    def put_graph(self, graph: str, ntriples: bytes) -> None:
        self._call("PUT", self._graph(graph), ntriples, {"Content-Type": "application/n-triples"})

    def drop_graph(self, graph: str) -> None:
        try:
            self._call("DELETE", self._graph(graph))
        except EngineError as err:
            if err.status != 404:
                raise

    def select(self, query: str) -> dict:
        # A query that names graphs itself sees them as they are. Any other query sees all graphs together: saying
        # so through the protocol would hide the named graphs from a GRAPH pattern, hence the two cases.
        params = {"query": query} if _GRAPH_RE.search(query) else {"query": query, "default-graph-uri": UNION}
        body = urllib.parse.urlencode(params).encode()
        raw = self._call("POST", f"/{self.dataset}/query", body,
                         {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/sparql-results+json, application/n-triples;q=0.5"})
        try:
            data = json.loads(raw)
        except ValueError:                           # CONSTRUCT / DESCRIBE come back as statements
            triples = list(ox.parse(raw, format=ox.RdfFormat.N_TRIPLES))
            return {"vars": ["subject", "predicate", "object"], "rows": [[_term(t.subject), _term(t.predicate), _term(t.object)] for t in triples]}
        if "boolean" in data:
            return {"vars": ["result"], "rows": [[{"type": "literal", "value": "true" if data["boolean"] else "false"}]]}
        names = data["head"]["vars"]
        fix = lambda b: None if b is None else {"type": "bnode" if b["type"] == "bnode" else b["type"], "value": b["value"],  # noqa: E731
                                                **({"lang": b["xml:lang"]} if b.get("xml:lang") else {}), **({"datatype": b["datatype"]} if b.get("datatype") else {})}
        return {"vars": names, "rows": [[fix(b.get(n)) for n in names] for b in data["results"]["bindings"]]}


def from_settings(s: dict):
    if (s or {}).get("kind") == "bundled":           # the Fuseki that comes with the desktop app
        from ontodesk.data import bundled
        address = bundled.url()
        if address:
            return HttpEngine(address, bundled.DATASET)
        return BuiltinEngine(store.DRAFTS.dir.parent / "datastore")     # it could not start: the app's own store takes over
    if (s or {}).get("kind") == "fuseki":
        if not s.get("url") or not s.get("dataset"):
            raise EngineError("Give the address of the graph engine and the name of its dataset.", 400)
        return HttpEngine(s["url"], s["dataset"], s.get("user") or "", s.get("password") or "")
    return BuiltinEngine(store.DRAFTS.dir.parent / "datastore")


def current():
    return from_settings(config.engine_settings())


def graphs(engine) -> dict[str, int]:
    res = engine.select("SELECT ?g (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } } GROUP BY ?g")
    return {r[0]["value"]: int(r[1]["value"]) for r in res["rows"] if r[0]}
