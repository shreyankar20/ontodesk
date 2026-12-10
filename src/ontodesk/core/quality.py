"""Ontology quality checks run on a graph model (plus SHACL validation when the files contain shapes)."""

from __future__ import annotations

from collections import Counter, deque

from rdflib import BNode, URIRef

from ontodesk.core.model import Model, term_key
from ontodesk.core.vocabulary import (
    CLASS_TYPES, DATATYPE, DEFINED_BY, DEFINITION_PREDS, DOMAIN, EQCLASS, KNOWN_VOCAB, LABEL_PREDS, namespace_of, NS,
    NUMERIC_TYPES, OWL, OWL_DEPRECATED, OWL_THING, PROP_TYPES, q, RANGE, RDF_LANGSTRING, RDFS_LITERAL, RDFS_RESOURCE,
    SH_NODE_SHAPE, SH_PROPERTY_SHAPE, SUBCLASS, XSD_STRING,
)


ITEM_CAP = 300


def _datatype_ok(expected: str, lit: dict) -> bool:
    actual = RDF_LANGSTRING if lit["lang"] else (lit["dt"] or XSD_STRING)
    if expected in (RDFS_LITERAL, actual):
        return True
    if expected == XSD_STRING and actual == RDF_LANGSTRING:
        return True
    return expected in NUMERIC_TYPES and actual in NUMERIC_TYPES


def run_quality_checks(m: Model) -> dict:
    R = m.R
    # "own" terms = IRIs in a namespace the open files actually define things in (and not a well-known
    # vocabulary), so external vocabularies (vann:, org:, time:, …) aren't reported as your problems
    own_ns = {namespace_of(k) for k in m.defined_in if not k.startswith("_:")} - {""}
    own = lambda k: (not k.startswith("_:") and not k.startswith(KNOWN_VOCAB)  # noqa: E731
                     and namespace_of(k) in own_ns)
    defined = lambda r: bool(r.out or r.lits)  # noqa: E731
    has_lit = lambda r, preds: any(lit["p"] in preds for lit in r.lits)  # noqa: E731
    label_preds, def_preds = set(LABEL_PREDS), set(DEFINITION_PREDS)
    checks: list[dict] = []

    def add(cid: str, severity: str, title: str, description: str, items: list[dict]) -> None:
        checks.append({"id": cid, "severity": severity, "title": title, "description": description,
                       "count": len(items), "items": items[:ITEM_CAP], "_all": items})     # _all: every item, for the download

    def node_item(key: str, message: str, **extra) -> dict:
        return {"node": key if key in R else None, "iri": key, "display": m.display(key), "message": message, **extra}

    kind_name = {"class": "class", "property": "property", "individual": "individual"}
    kind_plural = {"class": "classes", "property": "properties", "individual": "individuals"}
    punned = lambda rr: rr.kind == "class" or any(t in CLASS_TYPES for t in rr.types)  # noqa: E731
    PUN_NOTE = " (a class used as an individual, i.e. OWL punning)"
    terms = [r for r in R.values() if r.kind in ("class", "property") and defined(r) and own(r.key)]

    add("missing-definition", "warning", "Classes and properties without a definition",
        "No skos:definition, rdfs:comment or dct:description. Definitions are what people and agents read to understand a term.",
        [node_item(r.key, f"{kind_name[r.kind]} has no definition") for r in terms if not has_lit(r, def_preds)])

    labelled_kinds = ("class", "property", "individual")
    add("missing-label", "warning", "Terms without a label",
        "No skos:prefLabel, rdfs:label or dct:title, so only the raw IRI can be shown.",
        [node_item(r.key, f"{kind_name[r.kind]} has no label")
         for r in R.values() if r.kind in labelled_kinds and defined(r) and own(r.key) and not has_lit(r, label_preds)])

    add("individual-no-definition", "info", "Individuals without a definition",
        "Optional for individuals, but useful when they represent business concepts such as columns or codes.",
        [node_item(r.key, "individual has no definition")
         for r in R.values() if r.kind == "individual" and defined(r) and own(r.key) and not has_lit(r, def_preds)])

    groups: dict[tuple, list[str]] = {}
    for r in R.values():
        if r.kind not in labelled_kinds or not own(r.key):
            continue
        label = Model._first_lit(r, LABEL_PREDS)  # same precedence as the label shown everywhere else
        if label:
            groups.setdefault((r.kind, label.strip().lower()), []).append(r.key)
    dup_items = []
    for (kind, _), keys in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        keys = sorted(set(keys))
        if len(keys) > 1:
            label = Model._first_lit(R[keys[0]], LABEL_PREDS) or ""
            dup_items.append({"node": keys[0], "iri": keys[0], "display": m.display(keys[0]),
                              "message": f"“{label}” is the label of {len(keys)} {kind_plural[kind]}",
                              "nodes": keys[:50]})
    add("duplicate-labels", "info", "Same label on several terms",
        "Several resources of the same kind share a label. Often intended (e.g. the same SAP field on two tables), "
        "but it makes label-based search and mapping ambiguous.", dup_items)

    undeclared_props = []
    for p, n in m.pred_count.most_common():
        if own(p) and (p not in R or R[p].kind != "property"):
            example = next((r.key for r in R.values() if any(pp == p for pp, _ in r.out) or any(lit["p"] == p for lit in r.lits)), None)
            undeclared_props.append(node_item(p, f"used in {n} triple{'s' if n != 1 else ''} but never declared as a property",
                                              example=example, exampleDisplay=m.display(example) if example else None))
    add("undeclared-property", "warning", "Properties used but not declared",
        "Predicates in a namespace these files define terms in, with no property declaration "
        "(owl:ObjectProperty, owl:DatatypeProperty, owl:AnnotationProperty or rdf:Property).",
        undeclared_props)

    referenced = set()
    for r in R.values():
        referenced.update(r.types)
        for p, o in r.out:
            if p in (DOMAIN, RANGE, SUBCLASS, EQCLASS):
                referenced.add(o)
    add("undeclared-class", "warning", "Classes referenced but not declared",
        "Used as a type, superclass, domain or range, but never declared in the open files.",
        [node_item(k, "referenced as a class but has no declaration") for k in sorted(referenced)
         if own(k) and k in R and not defined(R[k])])

    add("untyped", "warning", "Resources without rdf:type",
        "Defined in the file but never given a type, so they can't be classified.",
        [node_item(r.key, "has triples but no rdf:type") for r in R.values()
         if r.kind == "individual" and defined(r) and own(r.key) and not r.types])

    # domain / range
    supers_cache: dict[str, set[str]] = {}

    def supers(t: str) -> set[str]:
        if t in supers_cache:
            return supers_cache[t]
        seen, queue = {t, OWL_THING, RDFS_RESOURCE}, deque([t])
        # vocabulary metaclasses: owl:Class ⊑ rdfs:Class, OWL property types ⊑ rdf:Property
        if t in CLASS_TYPES:
            seen |= CLASS_TYPES
        if t in PROP_TYPES:
            seen.add(q("rdf:Property"))
        while queue:
            x = queue.popleft()
            rx = R.get(x)
            if not rx:
                continue
            nxt = [o for p, o in rx.out if p in (SUBCLASS, EQCLASS)] + [s for p, s in rx.inc if p == EQCLASS]
            for o in nxt:
                if o not in seen:
                    seen.add(o)
                    queue.append(o)
        supers_cache[t] = seen
        return seen

    def conforms_one(types: list[str], a: str, depth: int = 0) -> bool:
        if a in (OWL_THING, RDFS_RESOURCE) or depth > 5:
            return True
        if not a.startswith("_:"):
            return any(a in supers(t) for t in types)
        ra = R.get(a)
        outs = dict(ra.out) if ra else {}
        for pred, need_all in ((OWL("unionOf"), False), (OWL("intersectionOf"), True)):
            if pred in outs:
                members = m._rdf_list(outs[pred]) or []
                if not members:
                    return True
                test = (conforms_one(types, x, depth + 1) for x in members)
                return all(test) if need_all else any(test)
        return True  # restriction / complement / oneOf: not evaluated here, so don't report it

    def conforms(types: list[str], allowed: list[str]) -> bool:
        # Lenient: any listed domain/range matches. (Strictly they intersect; see the multi-domain check.)
        return any(conforms_one(types, a) for a in allowed)

    domains = {r.key: [o for p, o in r.out if p == DOMAIN] for r in R.values() if r.kind == "property"}
    ranges = {r.key: [o for p, o in r.out if p == RANGE] for r in R.values() if r.kind == "property"}
    dom_items, rng_items = [], []
    for r in R.values():
        if not r.types or r.kind == "meta":
            continue
        uses = [(p, o, None) for p, o in r.out] + [(lit["p"], None, lit) for lit in r.lits]
        for p, o, lit in uses:
            doms = domains.get(p)
            if doms and not conforms(r.types, doms):
                dom_items.append(node_item(r.key, f"uses {m.display(p)}, whose domain is {', '.join(map(m.display, doms))}, "
                                                  f"but is typed {', '.join(map(m.display, r.types))}" + (PUN_NOTE if punned(r) else "")))
            rngs = ranges.get(p)
            if not rngs:
                continue
            if lit is not None:
                dt_ranges = [x for x in rngs if x.startswith(NS["xsd"]) or x in (RDFS_LITERAL, RDF_LANGSTRING)]
                if dt_ranges and not any(_datatype_ok(x, lit) for x in dt_ranges):
                    actual = "language-tagged string" if lit["lang"] else (m.display(lit["dt"]) if lit["dt"] else "plain string")
                    rng_items.append(node_item(r.key, f"{m.display(p)} = “{lit['v'][:60]}” is a {actual}, "
                                                      f"but the range is {', '.join(map(m.display, dt_ranges))}"))
            elif o is not None:
                ro = R.get(o)
                cls_ranges = [x for x in rngs if not x.startswith(NS["xsd"]) and x not in (RDFS_LITERAL, RDF_LANGSTRING)
                              and not (x in R and DATATYPE in R[x].types)]
                if cls_ranges and ro and ro.types and not conforms(ro.types, cls_ranges):
                    rng_items.append(node_item(r.key, f"{m.display(p)} points to {m.display(o)} (typed "
                                                      f"{', '.join(map(m.display, ro.types))}), but the range is "
                                                      f"{', '.join(map(m.display, cls_ranges))}" + (PUN_NOTE if punned(ro) else "")))
    multi = []
    for r in R.values():
        if r.kind != "property" or not own(r.key):
            continue
        for pred, word in ((DOMAIN, "rdfs:domain"), (RANGE, "rdfs:range")):
            vals = [o for p, o in r.out if p == pred]
            if len(vals) > 1:
                multi.append(node_item(r.key, f"{len(vals)} {word} values ({', '.join(map(m.display, vals[:6]))}"
                                              f"{', …' if len(vals) > 6 else ''}): a reasoner reads these as ALL applying at once. "
                                              f"For “any of these”, use one {word} with owl:unionOf"))
    add("multiple-domain-range", "info", "Several rdfs:domain / rdfs:range values on one property",
        "Multiple domain (or range) statements mean the intersection, not the union, which is rarely what was meant. "
        "The domain/range checks here accept any of them.", multi)

    add("domain-violation", "warning", "Domain violations",
        "A resource uses a property whose rdfs:domain doesn't match any of the resource's types (or their superclasses).",
        dom_items)
    add("range-violation", "warning", "Range violations",
        "A property's value doesn't match its rdfs:range: wrong class for object properties, wrong datatype for data properties.",
        rng_items)

    # subclass cycles. Not a contradiction in OWL: classes that are subclasses of each other are
    # equivalent. Redundant when owl:equivalentClass already says so; likely unintended otherwise.
    # Strongly connected components (iterative Tarjan), so deep hierarchies can't hit the recursion limit.
    def equivalent(a: str, b: str) -> bool:
        return (b in R and any(p == EQCLASS and o == b for p, o in R[a].out)) or \
               (a in R and b in R and any(p == EQCLASS and o == a for p, o in R[b].out))

    succ = {r.key: [o for p, o in r.out if p == SUBCLASS and o != r.key and o in R and R[o].kind == "class"]
            for r in R.values() if r.kind == "class"}
    index_of, low, on_stack, stack, sccs, counter = {}, {}, set(), [], [], 0
    for root in succ:
        if root in index_of:
            continue
        work = [(root, 0)]
        while work:
            v, i = work.pop()
            if i == 0:
                index_of[v] = low[v] = counter
                counter += 1
                stack.append(v)
                on_stack.add(v)
            nbrs = succ.get(v, [])
            if i < len(nbrs):
                work.append((v, i + 1))
                w = nbrs[i]
                if w not in index_of:
                    work.append((w, 0))
                elif w in on_stack:
                    low[v] = min(low[v], index_of[w])
                continue
            if low[v] == index_of[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) > 1:
                    sccs.append(sorted(comp))
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[v])

    cycle_items, redundant_items = [], []
    for comp in sccs:
        members = set(comp)
        inner = [(a, b) for a in comp for b in succ.get(a, []) if b in members]
        path = " \u21c4 ".join(map(m.display, comp[:12])) + (f" (+{len(comp) - 12} more)" if len(comp) > 12 else "")
        if all(equivalent(a, b) for a, b in inner):
            redundant_items.append(node_item(comp[0], f"{path}: already declared owl:equivalentClass, so these subClassOf links add nothing",
                                             nodes=comp[:50]))
        else:
            cycle_items.append(node_item(comp[0], f"{path}: subclasses of each other, which makes them equivalent; declare "
                                                  "owl:equivalentClass if intended, otherwise remove one subClassOf", nodes=comp[:50]))
    for r in R.values():
        if r.kind == "class" and any(p == SUBCLASS and o == r.key for p, o in r.out):
            redundant_items.append(node_item(r.key, f"{m.display(r.key)} rdfs:subClassOf itself: always true, so it adds nothing"))
    add("subclass-cycle", "warning", "Subclass cycles (classes become equivalent)",
        "Classes that are, directly or indirectly, subclasses of each other. Valid OWL, but it makes them the same class, "
        "which is usually unintended.", cycle_items)
    add("redundant-subclass", "info", "Redundant subClassOf links",
        "subClassOf links that add nothing: between classes already declared owl:equivalentClass, or from a class to itself.",
        redundant_items)

    deprecated = []
    for r in R.values():
        if any(lit["p"] == OWL_DEPRECATED and lit["v"].lower() in ("true", "1") for lit in r.lits):
            refs = [s for p, s in r.inc if p != DEFINED_BY]
            if refs:
                deprecated.append(node_item(r.key, f"marked owl:deprecated but still referenced by {len(refs)} triple{'s' if len(refs) != 1 else ''}",
                                            nodes=sorted(set(refs))[:50], nodesLabel="used by"))
    add("deprecated-in-use", "warning", "Deprecated terms still in use",
        "Terms marked owl:deprecated true that other resources still point to.", deprecated)

    add("orphan-class", "info", "Classes nothing points to",
        "No instances, no subclasses, no superclass, and not used as a domain or range.",
        [node_item(r.key, "isolated class") for r in R.values()
         if r.kind == "class" and defined(r) and own(r.key)
         and not [1 for p, _ in r.inc if p != DEFINED_BY] and not [1 for p, _ in r.out if p in (SUBCLASS, EQCLASS)]])

    # SHACL, when the open files contain shapes
    shape_preds = {NS["sh"] + x for x in ("targetClass", "targetNode", "targetSubjectsOf", "targetObjectsOf", "property")}
    shape_count = sum(1 for r in R.values() if SH_NODE_SHAPE in r.types or SH_PROPERTY_SHAPE in r.types
                      or (not r.blank and any(p in shape_preds for p, _ in r.out)))
    shacl_note = None
    if shape_count:
        try:
            from pyshacl import validate

            _, results_graph, _ = validate(m.graph, shacl_graph=m.graph, inference="none", abort_on_first=False, allow_warnings=True)
            sev_map = {"Violation": "error", "Warning": "warning", "Info": "info"}
            SH = NS["sh"]
            items = []
            for res in results_graph.subjects(URIRef(q("rdf:type")), URIRef(SH + "ValidationResult")):
                focus = results_graph.value(res, URIRef(SH + "focusNode"))
                path = results_graph.value(res, URIRef(SH + "resultPath"))
                msg = results_graph.value(res, URIRef(SH + "resultMessage"))
                sev = results_graph.value(res, URIRef(SH + "resultSeverity"))
                fk = term_key(focus) if focus is not None else ""
                sev_name = sev_map.get(str(sev).rsplit("#", 1)[-1], "error") if sev is not None else "error"
                text = (f"{m.display(str(path))}: " if path is not None and not isinstance(path, BNode) else "") + (str(msg) if msg else "fails a shape constraint")
                items.append({**node_item(fk, text), "severity": sev_name})
            add("shacl", "error" if any(i["severity"] == "error" for i in items) else "warning",
                f"SHACL validation ({shape_count} shape{'s' if shape_count != 1 else ''})",
                "Results of validating the open files against the SHACL shapes they contain.", items)
        except Exception as err:  # pyshacl missing or a malformed shape
            shacl_note = f"SHACL shapes found, but validation could not run: {err}"
    summary = Counter()
    for c in checks:
        if c["count"]:
            summary[c["severity"]] += c["count"]
    return {"summary": {"error": summary["error"], "warning": summary["warning"], "info": summary["info"]},
            "checks": checks, "shapes": shape_count, "note": shacl_note, "byFile": _by_file(m, checks)}


def _by_file(m: Model, checks: list[dict]) -> list[dict]:
    """The findings once more, per open file: a finding belongs to the file(s) that define its term; those about a
    term no open file defines come last, under no file. Empty when one file is open (the report is that file's)."""
    names = {f["id"]: f["name"] for f in m.files}
    if len(names) < 2:
        return []
    groups: dict = {fid: {} for fid in names}
    groups[None] = {}
    for c in checks:
        for it in c["_all"]:
            key = it.get("iri") or it.get("node") or ""
            for fid in [f for f in m.defined_in.get(key, []) if f in names] or [None]:
                groups[fid].setdefault(c["id"], []).append(it)
    out = []
    for fid, got in groups.items():
        if fid is None and not got:
            continue
        tally = Counter()
        mine = []
        for c in checks:
            items = got.get(c["id"])
            if not items:
                continue
            tally[c["severity"]] += len(items)
            mine.append({"id": c["id"], "severity": c["severity"], "title": c["title"], "description": c["description"], "count": len(items), "items": items[:ITEM_CAP]})
        out.append({"id": fid, "name": names.get(fid, ""), "summary": {k: tally[k] for k in ("error", "warning", "info")}, "checks": mine})
    return out


def quality_csv(m: Model, more: list[list[str]] | None = None) -> str:
    """Every issue of the quality report as CSV, one row per issue (not only the first ones the tab shows).
    `more`: rows of findings from elsewhere (the loaded data), added after those of the files."""
    import csv
    import io
    names = {f["id"]: f["name"] for f in m.files}
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["Severity", "Check", "Term", "Address", "Message", "Related terms", "File"])
    order = {"error": 0, "warning": 1, "info": 2}
    for c in sorted(m.quality()["checks"], key=lambda c: (order.get(c["severity"], 3), c["title"])):
        for it in c["_all"]:
            related = [m.display(k) for k in it.get("nodes") or []] + ([m.display(it["example"])] if it.get("example") else [])
            key = it.get("iri") or it.get("node") or ""
            w.writerow([it.get("severity") or c["severity"], c["title"], it.get("display") or (m.display(key) if key else ""), "" if key.startswith("_:") else key,
                        it.get("message") or "", "; ".join(related), "; ".join(names.get(f, f) for f in m.defined_in.get(key, []))])
    w.writerows(more or [])
    return out.getvalue()
