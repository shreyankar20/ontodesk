"""The graph model: every resource of the open files classified as class, property, individual, ontology or blank node."""

from __future__ import annotations

from collections import Counter
import gzip
import hashlib
import json
import re
import threading

from rdflib import BNode, Graph, Literal, URIRef

from ontodesk.core.vocabulary import (
    CLASS_POSITION_PREDS, CLASS_TYPES, DATATYPE, DEFINED_BY, DEFINITION_PREDS, DOMAIN, EQCLASS, EQPROP, INVERSE,
    is_meta, LABEL_PREDS, ON_PROPERTY, OWL, OWL_IMPORTS, OWL_ONTOLOGY, PROP_TYPES, RANGE, RDF_FIRST, RDF_NIL,
    RDF_REST, RDF_TYPE, SUBCLASS, SUBPROP, SYMMETRIC,
)


def term_key(t) -> str:
    return "_:" + str(t) if isinstance(t, BNode) else str(t)

_DERIVED_FROM = "http://www.w3.org/ns/prov#wasDerivedFrom"


class Resource:
    __slots__ = ("key", "blank", "types", "out", "inc", "lits", "kind", "external", "primary_type")

    def __init__(self, key: str):
        self.key = key
        self.blank = key.startswith("_:")
        self.types: list[str] = []
        self.out: list[tuple[str, str]] = []
        self.inc: list[tuple[str, str]] = []
        self.lits: list[dict] = []
        self.kind = ""
        self.external = False
        self.primary_type: str | None = None


class Model:
    """triples: (subject key, predicate IRI, object key or None, literal (value, lang, datatype) or None)."""

    def __init__(self, files: list[dict], triples: list[tuple], prefixes: dict, defined_in: dict[str, list[str]]):
        self.files = files
        self.defined_in = defined_in
        self.triples = triples
        self.triple_count = len(triples)
        self._graph: Graph | None = None
        self._graph_lock = threading.Lock()
        self._graph_bytes: bytes | None = None
        self._graph_gz: bytes | None = None
        self._quality: dict | None = None

        ns_list = [(p, ns) for p, ns in prefixes.items() if ns and ns[-1] in "#/:"]
        ns_list.sort(key=lambda x: (-len(x[1]), x[0] == ""))
        self._ns_list = ns_list
        self.prefixes = prefixes
        self._disp: dict[str, str] = {}

        R: dict[str, Resource] = {}

        def res(k: str) -> Resource:
            r = R.get(k)
            if r is None:
                r = R[k] = Resource(k)
            return r

        pred_count: Counter = Counter()
        obj_pred_count: Counter = Counter()  # uses with a resource (not literal) object = drawable edges
        for sk, pk, ok, lit in triples:
            pred_count[pk] += 1
            if lit is not None:
                res(sk).lits.append({"p": pk, "v": lit[0], "lang": lit[1], "dt": lit[2]})
            else:
                obj_pred_count[pk] += 1
                res(sk).out.append((pk, ok))
                res(ok).inc.append((pk, sk))
                if pk == RDF_TYPE and ok not in res(sk).types:
                    res(sk).types.append(ok)
        for r in R.values():
            r.out.sort()
            r.inc.sort()
            r.lits.sort(key=lambda lit: (lit["p"], not (lit["lang"] or "").lower().split("-")[0] in ("en", ""), lit["lang"] != "", lit["v"]))
            r.types.sort()

        class_like: set[str] = set()
        for r in R.values():
            for t in r.types:
                if not is_meta(t):
                    class_like.add(t)
                if t in CLASS_TYPES:
                    class_like.add(r.key)
            for p, o in r.out:
                if p in (SUBCLASS, EQCLASS):
                    class_like.add(r.key)
                    if not o.startswith("_:") and not is_meta(o):
                        class_like.add(o)
                elif p in CLASS_POSITION_PREDS and not o.startswith("_:") and not is_meta(o):
                    # rdfs:domain/range targets and restriction fillers are classes, even if never declared
                    class_like.add(o)

        # untyped properties still recognisable from how they are used
        prop_like: set[str] = set()
        ontology_like: set[str] = set()
        for r in R.values():
            for p, o in r.out:
                if p in (SUBPROP, INVERSE, EQPROP):
                    prop_like.add(r.key)
                    if not o.startswith("_:"):
                        prop_like.add(o)
                elif p in (DOMAIN, RANGE):
                    prop_like.add(r.key)
                elif p == ON_PROPERTY and not o.startswith("_:"):
                    prop_like.add(o)
                elif p == OWL_IMPORTS and not o.startswith("_:"):
                    ontology_like.add(o)
        datatypes = {r.key for r in R.values() if DATATYPE in r.types}
        class_like -= datatypes

        self.inverse_of: dict[str, str] = {}
        self.symmetric: set[str] = set()
        type_counts: Counter = Counter()
        for r in R.values():
            types = set(r.types)
            # the term of the vocabulary a class was made from: said of the class, not a thing of the ontology itself
            source_only = not r.out and not r.lits and not types and r.inc and all(p == _DERIVED_FROM for p, _ in r.inc)
            if is_meta(r.key) or source_only:
                r.kind = "meta"
            elif OWL_ONTOLOGY in types or (r.key in ontology_like and not types):
                r.kind = "ontology"
            elif types & PROP_TYPES or (r.key in prop_like and not r.blank and r.key not in class_like):
                r.kind = "property"
            elif r.blank:
                r.kind = "blank"
            elif r.key in class_like:
                r.kind = "class"
            else:
                r.kind = "individual"
            r.external = not r.out and not r.lits
            for p, o in r.out:
                # only named inverses: an anonymous `[ owl:inverseOf ex:p ]` in a restriction must not
                # overwrite the real partner of ex:p
                if p == INVERSE and not r.blank and not o.startswith("_:"):
                    self.inverse_of[r.key] = o
                    self.inverse_of[o] = r.key
            if SYMMETRIC in types:
                self.symmetric.add(r.key)

        # Primary type = the most specific of an individual's types (not a superclass of another one),
        # alphabetical among equals. Drives colour, legend grouping and the type badge.
        sup_direct: dict[str, set[str]] = {}
        for r in R.values():
            for p, o in r.out:
                if p == SUBCLASS and not o.startswith("_:"):
                    sup_direct.setdefault(r.key, set()).add(o)
        anc_cache: dict[str, set[str]] = {}

        def ancestors(c: str) -> set[str]:
            if c in anc_cache:
                return anc_cache[c]
            seen, todo = set(), list(sup_direct.get(c, ()))
            while todo:
                x = todo.pop()
                if x in seen:
                    continue
                seen.add(x)
                todo.extend(sup_direct.get(x, ()))
            seen.discard(c)
            anc_cache[c] = seen
            return seen

        for r in R.values():
            cands = [t for t in r.types if not is_meta(t)]
            if len(cands) > 1:
                above = set().union(*(ancestors(t) for t in cands))
                cands = [t for t in cands if t not in above] or cands
            r.primary_type = cands[0] if cands else None
            if r.kind == "individual":
                type_counts[r.primary_type] += 1

        self.R = R
        self.pred_count = pred_count
        self.obj_pred_count = obj_pred_count
        self.type_counts = type_counts
        self.edges = self._build_edges()

    # ---- naming ----
    def compact(self, iri: str) -> str | None:
        for prefix, ns in self._ns_list:
            if iri.startswith(ns) and len(iri) > len(ns):
                local = iri[len(ns):]
                if not re.search(r'[\s<>"{}|^`\\]', local):
                    return f"{prefix}:{local}"
        return None

    def display(self, key: str) -> str:
        # memoised: quality checks and serialisation ask for the same names ~1M times on big files
        d = self._disp.get(key)
        if d is None:
            d = self._disp[key] = self._display(key)
        return d

    def _display(self, key: str) -> str:
        if key.startswith("_:"):
            # rdflib ids share a long per-document prefix, so the head is identical for every blank
            # node in a file; a short hash keeps them distinguishable
            return "_:b" + hashlib.sha1(key.encode()).hexdigest()[:7]
        return self.compact(key) or f"<{key}>"

    def local(self, key: str) -> str:
        if key.startswith("_:"):
            return self.display(key)
        c = self.compact(key)
        if c:
            return c.split(":", 1)[1] or c
        m = re.search(r"[#/]([^#/]+)[#/]?$", key)
        return m.group(1) if m else key

    @staticmethod
    def _first_lit(r: Resource, preds: list[str]) -> str | None:
        for p in preds:
            for lit in r.lits:
                if lit["p"] == p:
                    return lit["v"]
        return None

    # ---- edges ----
    def _build_edges(self) -> list[dict]:
        edges: list[dict] = []
        index: dict[tuple, dict] = {}
        for key in sorted(self.R):
            r = self.R[key]
            if r.kind == "meta":
                continue
            for p, o in r.out:
                target = self.R.get(o)
                if target is None or target.kind == "meta" or p == DEFINED_BY:
                    continue
                k = (r.key, p, o)
                if k in index:
                    continue
                inv = self.inverse_of.get(p)
                if inv:
                    existing = index.get((o, inv, r.key))
                    if existing:
                        existing["inversePred"] = p
                        continue
                if p in self.symmetric and (o, p, r.key) in index:
                    continue
                e = {"id": f"e{len(edges)}", "from": r.key, "to": o, "pred": p,
                     "isType": p == RDF_TYPE, "inversePred": None}
                edges.append(e)
                index[k] = e
        return edges

    # ---- serialisation ----
    def node_summary(self, r: Resource) -> dict:
        d = {
            "id": r.key, "kind": r.kind, "external": r.external,
            "display": self.display(r.key), "local": self.local(r.key),
            "label": self._first_lit(r, LABEL_PREDS),
            "definition": self._first_lit(r, DEFINITION_PREDS),
            "primaryType": r.primary_type, "types": r.types,
            "isSubject": bool(r.out or r.lits),
        }
        if r.kind == "property":
            d["uses"] = self.pred_count.get(r.key, 0)
            d["objectUses"] = self.obj_pred_count.get(r.key, 0)
        if r.blank:
            ex = self.class_expr(r.key)
            if ex:
                d["expr"] = ex
        return d

    def list_owner(self, cell: str, limit: int = 10_000) -> str | None:
        """For an RDF list cell, the blank node / resource whose property points at the list head."""
        cur, seen = cell, set()
        while cur not in seen and len(seen) < limit:
            seen.add(cur)
            rc = self.R.get(cur)
            if rc is None:
                return None
            prev = next((s for p, s in rc.inc if p == RDF_REST), None)
            if prev is None:
                return next((s for p, s in rc.inc if p != RDF_REST), None)
            cur = prev
        return None

    def anchor_of(self, key: str, limit: int = 50) -> str | None:
        """Nearest IRI subject whose block contains this (blank) node; the key itself for IRIs."""
        cur, seen = key, set()
        while cur.startswith("_:") and cur not in seen and len(seen) < limit:
            seen.add(cur)
            rc = self.R.get(cur)
            parent = next((s for _, s in rc.inc), None) if rc else None
            if parent is None:
                return None
            cur = parent
        return None if cur.startswith("_:") else cur

    # ---- anonymous class expressions, rendered Manchester-style ("hasBank some Bank") ----
    def _rdf_list(self, key: str, limit: int = 200) -> list[str] | None:
        items, seen = [], set()
        while key != RDF_NIL and key not in seen and len(items) < limit:
            seen.add(key)
            r = self.R.get(key)
            if r is None:
                return None
            first = next((o for p, o in r.out if p == RDF_FIRST), None)
            first_lit = next((lit["v"] for lit in r.lits if lit["p"] == RDF_FIRST), None)
            rest = next((o for p, o in r.out if p == RDF_REST), None)
            if (first is None and first_lit is None) or rest is None:
                return None
            items.append(first if first is not None else '"' + first_lit + '"')
            key = rest
        return items

    def class_expr(self, key: str, depth: int = 0) -> str | None:
        """Readable text for a blank-node class expression, or None if it isn't one."""
        if depth > 6:
            return "…"
        r = self.R.get(key)
        if r is None or not r.blank:
            return None

        def term(k: str) -> str:
            if k.startswith('"'):
                return k
            if k.startswith("_:"):
                inner = self.class_expr(k, depth + 1)
                return f"({inner})" if inner else self.display(k)
            return self.display(k)

        out = {}
        for p, o in r.out:
            out.setdefault(p, o)
        lit = {}
        for li in r.lits:
            lit.setdefault(li["p"], li["v"])

        if INVERSE in out and OWL("onProperty") not in out:
            return "inverse " + term(out[INVERSE])
        prop = out.get(OWL("onProperty"))
        if prop:
            pn = term(prop)
            if OWL("someValuesFrom") in out:
                return f"{pn} some {term(out[OWL('someValuesFrom')])}"
            if OWL("allValuesFrom") in out:
                return f"{pn} only {term(out[OWL('allValuesFrom')])}"
            if OWL("hasValue") in out:
                return f"{pn} value {term(out[OWL('hasValue')])}"
            if OWL("hasValue") in lit:
                return f'{pn} value "{lit[OWL("hasValue")]}"'
            if OWL("hasSelf") in lit:
                return f"{pn} Self"
            filler = out.get(OWL("onClass")) or out.get(OWL("onDataRange"))
            for card, word in (("qualifiedCardinality", "exactly"), ("cardinality", "exactly"),
                               ("minQualifiedCardinality", "min"), ("minCardinality", "min"),
                               ("maxQualifiedCardinality", "max"), ("maxCardinality", "max")):
                if OWL(card) in lit:
                    return f"{pn} {word} {lit[OWL(card)]}" + (f" {term(filler)}" if filler else "")
            return f"{pn} (restriction)"

        for pred, word in ((OWL("intersectionOf"), " and "), (OWL("unionOf"), " or ")):
            if pred in out:
                items = self._rdf_list(out[pred])
                if items is not None:
                    return word.join(map(term, items))
        if OWL("complementOf") in out:
            return "not " + term(out[OWL("complementOf")])
        if OWL("oneOf") in out:
            items = self._rdf_list(out[OWL("oneOf")])
            if items is not None:
                return "{" + ", ".join(map(term, items)) + "}"
        return None

    def ref(self, key: str) -> dict:
        r = self.R.get(key)
        if r is None or r.kind == "meta":
            return {"id": key, "kind": "meta", "display": self.display(key), "local": self.local(key)}
        d = self.node_summary(r)
        if d["definition"] and len(d["definition"]) > 400:
            d["definition"] = d["definition"][:399] + "…"
        return d

    def graph_json(self) -> dict:
        nodes = [self.node_summary(r) for r in self.R.values() if r.kind != "meta"]
        preds = {e["pred"] for e in self.edges} | {e["inversePred"] for e in self.edges if e["inversePred"]}
        kinds = Counter(r.kind for r in self.R.values() if r.kind != "meta")
        return {
            "files": self.files,
            "classFiles": {k: self.defined_in[k] for k, r in self.R.items() if r.kind == "class" and k in self.defined_in},     # which open file(s) define each class
            "prefixes": self.prefixes,
            "stats": {"triples": self.triple_count, "kinds": dict(kinds), "edges": len(self.edges)},
            "nodes": nodes,
            "edges": self.edges,
            "predicates": {p: self.ref(p) for p in sorted(preds)},
            "typeCounts": [
                {"type": t, "display": self.display(t) if t else "untyped individual", "count": c}
                for t, c in self.type_counts.most_common()
            ],
            "symmetric": sorted(self.symmetric),
        }

    def node_json(self, key: str) -> dict:
        r = self.R.get(key)
        if r is None:
            raise KeyError(key)
        refs_keys = set(r.types) | {o for _, o in r.out} | {s for _, s in r.inc}
        refs_keys |= {p for p, _ in r.out} | {p for p, _ in r.inc} | {lit["p"] for lit in r.lits}
        for lit in r.lits:
            if lit["dt"]:
                refs_keys.add(lit["dt"])
        d = self.node_summary(r)
        # The same fact can be stated from both ends: "A p B" and "B inv(p) A" (owl:inverseOf), or
        # "A p B" and "B p A" for a symmetric p. Tag both halves so the inspector can show it once.
        inc_set = set(r.inc)
        out_list, mirrored_in = [], set()
        for p, o in r.out:
            e = {"p": p, "o": o}
            inv = self.inverse_of.get(p)
            if inv and (inv, o) in inc_set:
                e["alsoAs"] = inv
                mirrored_in.add((inv, o))
            elif p in self.symmetric and (p, o) in inc_set and o != key:
                e["alsoAs"] = p
                mirrored_in.add((p, o))
            out_list.append(e)
        in_list = []
        for p, s in r.inc:
            e = {"p": p, "s": s}
            if (p, s) in mirrored_in:
                e["mirror"] = True
            elif self.inverse_of.get(p):
                e["inverse"] = self.inverse_of[p]
            in_list.append(e)
        refs_keys |= set(self.inverse_of.get(p) for p, _ in r.inc if self.inverse_of.get(p))
        # Blank nodes are written inside some IRI subject's block: point at that block.
        anchor = self.anchor_of(key)
        # rdf:first from a list cell: report the expression owning the list instead ("member of A or B")
        member_of = []
        for p, s in r.inc:
            if p == RDF_FIRST:
                owner = self.list_owner(s)
                if owner:
                    member_of.append(owner)
                    refs_keys.add(owner)
                    oa = self.anchor_of(owner)
                    if oa:
                        refs_keys.add(oa)
        member_of = sorted(set(member_of))
        d.update({
            "lits": r.lits,
            "out": out_list,
            "in": in_list,
            "refs": {k: self.ref(k) for k in refs_keys},
            "definedIn": self.defined_in.get(anchor, []) if anchor else [],
            "anchor": anchor if anchor != key else None,
            "memberOf": member_of,
        })
        return d

    # ---- SPARQL result cells ----
    def cell(self, t) -> dict | None:
        if t is None:
            return None
        if isinstance(t, Literal):
            return {"t": "lit", "v": str(t), "lang": t.language or "",
                    "dt": self.display(str(t.datatype)) if t.datatype else ""}
        key = term_key(t)
        return {"t": "bnode" if isinstance(t, BNode) else "uri", "v": key, "d": self.display(key)}

    # ---- quality checks ----
    @property
    def graph(self) -> Graph:
        """rdflib graph, built only when needed (SPARQL, SHACL): parsing and the model don't use it."""
        if self._graph is None:
            with self._graph_lock:
                if self._graph is None:
                    g = Graph(bind_namespaces="none")
                    term = lambda k: BNode(k[2:]) if k.startswith("_:") else URIRef(k)  # noqa: E731
                    g.addN((term(s), URIRef(p),
                            Literal(lit[0], lang=lit[1] or None, datatype=URIRef(lit[2]) if lit[2] and not lit[1] else None)
                            if lit is not None else term(o), g) for s, p, o, lit in self.triples)
                    self._graph = g
        return self._graph

    def graph_bytes(self) -> bytes:
        """Serialized /api/graph response, cached: rebuilding a big one costs seconds on every reopen."""
        if self._graph_bytes is None:
            self._graph_bytes = json.dumps(self.graph_json(), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return self._graph_bytes

    def graph_gzip(self) -> bytes:
        """Same, gzip-compressed once (the middleware would otherwise recompress ~35 MB per request)."""
        if self._graph_gz is None:
            self._graph_gz = gzip.compress(self.graph_bytes(), compresslevel=5)
        return self._graph_gz

    def quality(self) -> dict:
        if self._quality is None:
            from ontodesk.core.quality import run_quality_checks   # here, not at the top: quality imports this module
            self._quality = run_quality_checks(self)
        return self._quality
