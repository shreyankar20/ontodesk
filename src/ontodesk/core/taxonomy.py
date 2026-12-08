"""The taxonomy: the terms of the vocabulary arranged from broad to narrow.

Each term has at most one broader term, kept as `skos:broader` in the vocabulary file, so the tree travels with the
vocabulary and stays standard SKOS. A term without a broader one and with narrower ones is the top of a tree; a term
with neither is not placed yet.

The app proposes where a term belongs. A proposal comes from what a document said ("an overdue fee is a kind of
fee", kept as a note when the term was added) or from the name itself ("Overdue fee" ends with "Fee",
"Zettelkatalog" with "Katalog", "Holder of a pass" opens with "Holder"). Nothing is placed without a person saying so."""
from __future__ import annotations

from rdflib import Literal, URIRef
from rdflib.namespace import SKOS

from ontodesk.core import vocab
from ontodesk.core.store import ApiError, lock

KIND_OF = "A kind of: "         # an editorial note: what a document said this term is a kind of
NOT_UNDER = "Not under: "       # an editorial note: a proposal a person turned down, so that it is not made again
# the small words after which a name says what belongs to the thing, not what kind of thing it is: "Holder of a pass", "Reader with a card"
_JOINS = {"of", "for", "in", "on", "to", "with", "without", "by", "at", "from", "under", "per",
          "von", "der", "des", "für", "zur", "zum", "im", "an", "auf", "mit", "ohne", "bei", "aus", "nach", "unter", "pro"}


def _parents(g) -> dict[URIRef, URIRef]:
    """The one broader term of each term: the first by address where a file gives several; never itself."""
    concepts = set(vocab._concepts(g))
    out = {}
    for s in concepts:
        up = sorted(o for o in g.objects(s, SKOS.broader) if isinstance(o, URIRef) and o in concepts and o != s)
        if up:
            out[s] = up[0]
    for s in concepts:                               # a file that says it only the other way round
        for o in g.objects(s, SKOS.narrower):
            if isinstance(o, URIRef) and o in concepts and o != s and o not in out:
                out[o] = s
    # a ring has no top: the link that closes it is left out
    for s in sorted(out, key=str):
        seen, at = {s}, out.get(s)
        while at is not None:
            if at in seen:
                del out[s]
                break
            seen.add(at)
            at = out.get(at)
    return out


def _above(parents: dict, s) -> list:
    out, at = [], parents.get(s)
    while at is not None and at not in out:
        out.append(at)
        at = parents.get(at)
    return out


def tree() -> dict:
    """The terms as trees, with the terms not placed yet and how many proposals wait."""
    g = vocab._graph()
    terms = {URIRef(t["iri"]): t for t in vocab._terms(g)}
    parents = _parents(g)
    kids: dict[URIRef, list[URIRef]] = {}
    for child, parent in parents.items():
        kids.setdefault(parent, []).append(child)

    def node(s, depth: int = 0) -> dict:
        t = terms[s]
        below = [node(c, depth + 1) for c in sorted(kids.get(s, []), key=lambda c: terms[c]["label"].lower())]
        return {"iri": t["iri"], "label": t["label"], "definition": t["definition"], "status": t["status"], "alt": t["alt"], "children": below,
                "count": sum(1 + c["count"] for c in below), "depth": depth}
    tops = sorted((s for s in terms if s not in parents and s in kids), key=lambda s: terms[s]["label"].lower())
    loose = sorted((s for s in terms if s not in parents and s not in kids), key=lambda s: terms[s]["label"].lower())
    roots = [node(s) for s in tops]
    return {"roots": roots, "loose": [{"iri": terms[s]["iri"], "label": terms[s]["label"], "definition": terms[s]["definition"], "status": terms[s]["status"]} for s in loose],
            "total": len(terms), "placed": len(terms) - len(loose), "trees": len(roots), "deepest": max((_depth(r) for r in roots), default=0),
            "proposals": len(_proposals(g, terms, parents))}


def _depth(n: dict) -> int:
    return 1 + max((_depth(c) for c in n["children"]), default=0)


def _notes(g, s, opening: str) -> list[str]:
    return [str(o)[len(opening):].strip() for o in g.objects(s, SKOS.editorialNote) if str(o).startswith(opening)]


def _by_name(terms: dict) -> dict[str, URIRef]:
    out = {}
    for s, t in terms.items():
        for name in (t["label"], *t["alt"]):
            out.setdefault(vocab._key(name), s)
    return out


def _proposals(g, terms: dict, parents: dict) -> list[dict]:
    """Where terms without a broader one could belong, strongest reason first."""
    names = _by_name(terms)
    out = []
    for s, t in terms.items():
        if s in parents:
            continue
        refused = {vocab._key(n) for n in _notes(g, s, NOT_UNDER)}

        def fits(p) -> bool:
            return p is not None and p != s and s not in _above(parents, p) and vocab._key(terms[p]["label"]) not in refused
        found = None
        for said in _notes(g, s, KIND_OF):           # 1. a document said so
            p = names.get(vocab._key(said))
            if fits(p):
                found = (p, "document", f"A document says it is a kind of {terms[p]['label']}.")
                break
        if found is None:                            # 2. the name says so
            words = t["label"].split()
            low = [w.lower() for w in words]
            join = next((i for i, w in enumerate(low) if w in _JOINS and 0 < i < len(low) - 1), None)
            if join is not None:                     # "Holder of a pass": the kind of thing is named before "of"
                for k in range(join):
                    p = names.get(vocab._key(" ".join(words[k:join])))
                    if fits(p):
                        found = (p, "name", f"Its name opens with {terms[p]['label']}.")
                        break
            else:
                for k in range(1, len(words)):       # "Overdue fee": the longest ending that is a term itself
                    p = names.get(vocab._key(" ".join(words[k:])))
                    if fits(p):
                        found = (p, "name", f"Its name ends with {terms[p]['label']}.")
                        break
            if found is None and len(words) == 1:    # "Zettelkatalog": a word that ends with another term, as German forms its kinds
                me = low[0]
                ends = [(p, vocab._key(terms[p]["label"])) for p in terms if p != s and " " not in terms[p]["label"]]
                ends = [(p, k) for p, k in ends if len(k) >= 4 and len(me) >= len(k) + 3 and me.endswith(k) and fits(p)]
                if ends:
                    p = max(ends, key=lambda x: len(x[1]))[0]
                    found = (p, "name", f"Its name ends with {terms[p]['label']}.")
        if found:
            p, kind, why = found
            out.append({"child": t["iri"], "childLabel": t["label"], "parent": terms[p]["iri"], "parentLabel": terms[p]["label"], "kind": kind, "why": why})
    return sorted(out, key=lambda x: (x["kind"] != "document", x["parentLabel"].lower(), x["childLabel"].lower()))


def proposals() -> dict:
    g = vocab._graph()
    terms = {URIRef(t["iri"]): t for t in vocab._terms(g)}
    return {"proposals": _proposals(g, terms, _parents(g))}


def _place(g, child: URIRef, parent: URIRef | None) -> None:
    g.remove((child, SKOS.broader, None))
    g.remove((None, SKOS.narrower, child))
    for note in list(g.objects(child, SKOS.editorialNote)):
        if str(note).startswith(KIND_OF):
            g.remove((child, SKOS.editorialNote, note))      # the hint has done its work
    if parent is not None:
        g.add((child, SKOS.broader, parent))


def move(iris: list[str], broader: str | None) -> dict:
    """Put terms under a broader term, or at the top (no broader term). A term cannot go under itself or under one
    of its own narrower terms; such a move is left out and named."""
    with lock:
        g = vocab._graph()
        concepts = set(vocab._concepts(g))
        target = URIRef(broader) if broader else None
        if target is not None and target not in concepts:
            raise ApiError(404, "not_found", "That broader term is not in the vocabulary (any more).")
        moved, refused = 0, []
        for iri in iris:
            s = URIRef(iri)
            if s not in concepts:
                continue
            parents = _parents(g)
            if target is not None and (s == target or s in _above(parents, target)):
                refused.append({"iri": iri, "label": vocab._term(g, s)["label"], "why": "it cannot go under itself or under one of its own narrower terms"})
                continue
            if parents.get(s) == target:
                continue
            _place(g, s, target)
            moved += 1
        if moved:
            vocab._write(g, vocab.namespace(g))
        return {"moved": moved, "refused": refused}


def accept(pairs: list[dict]) -> dict:
    """Take proposals: each term goes under the broader term proposed for it."""
    moved, refused = 0, []
    for pair in pairs:
        got = move([str(pair.get("child") or "")], str(pair.get("parent") or "") or None)
        moved += got["moved"]
        refused += got["refused"]
    return {"moved": moved, "refused": refused}


def dismiss(pairs: list[dict]) -> dict:
    """Turn proposals down: they are not made again."""
    with lock:
        g = vocab._graph()
        concepts = set(vocab._concepts(g))
        n = 0
        for pair in pairs:
            s, p = URIRef(str(pair.get("child") or "")), URIRef(str(pair.get("parent") or ""))
            if s not in concepts or p not in concepts:
                continue
            label = vocab._term(g, p)["label"]
            for note in list(g.objects(s, SKOS.editorialNote)):
                if str(note).startswith(KIND_OF) and vocab._key(str(note)[len(KIND_OF):]) == vocab._key(label):
                    g.remove((s, SKOS.editorialNote, note))
            g.add((s, SKOS.editorialNote, Literal(NOT_UNDER + label, lang=vocab.LANG)))
            n += 1
        if n:
            vocab._write(g, vocab.namespace(g))
        return {"dismissed": n}


def hint(pairs: list[tuple[str, str]]) -> int:
    """Keep what documents said: (name of a term, name of what it is a kind of). The note waits as a proposal."""
    with lock:
        g = vocab._graph()
        terms = {URIRef(t["iri"]): t for t in vocab._terms(g)}
        names = _by_name(terms)
        n = 0
        for child, kind_of in pairs:
            s = names.get(vocab._key(child))
            said = " ".join(str(kind_of or "").split())
            if s is None or not said or vocab._key(said) == vocab._key(child) or (s, SKOS.broader, None) in g:
                continue
            if not any(vocab._key(x) == vocab._key(said) for x in _notes(g, s, KIND_OF)):
                g.add((s, SKOS.editorialNote, Literal(KIND_OF + said, lang=vocab.LANG)))
                n += 1
        if n:
            vocab._write(g, vocab.namespace(g))
        return n


def outline(only: set[str] | None = None) -> list[dict]:
    """The trees as lines from top to bottom, each with its level: for the export. With `only`, the trees of those
    terms alone: a term whose broader term is left out stands at the top."""
    out = []

    def walk(n: dict, level: int, path: list[str]) -> None:
        inside = only is None or n["iri"] in only
        if inside:
            out.append({"level": level, "label": n["label"], "status": n["status"], "definition": n["definition"], "path": " > ".join([*path, n["label"]]), "iri": n["iri"]})
        for c in n["children"]:
            walk(c, level + 1 if inside else 1, [*path, n["label"]] if inside else [])
    got = tree()
    for r in got["roots"]:
        walk(r, 1, [])
    return out


def with_broader(iris: list[str]) -> list[str]:
    """The given terms and every term above them, so that none stands under a term that is missing."""
    g = vocab._graph()
    parents = _parents(g)
    out = list(dict.fromkeys(iris))
    seen = set(out)
    for iri in list(out):
        for up in _above(parents, URIRef(iri)):
            if str(up) not in seen:
                seen.add(str(up))
                out.append(str(up))
    return out


def for_other_tools(iris: list[str] | None = None) -> str:
    """The vocabulary as SKOS for a tool that is not this app: the chosen terms (all, without `iris`), each tree also
    said from the top down (`skos:narrower`) and its top named (`skos:hasTopConcept`), which is where such tools start
    drawing. The app's own notes about proposals are left out. The file in the workspace is not changed."""
    from rdflib import Graph
    from rdflib.namespace import RDF

    src = vocab._graph()
    ns = vocab.namespace(src)
    scheme = vocab._scheme(src) or URIRef(ns.rstrip("/#") or ns)
    keep = {URIRef(i) for i in iris} if iris else set(vocab._concepts(src))
    parents = {c: p for c, p in _parents(src).items() if c in keep and p in keep}
    g = Graph()
    for s, p, o in src:
        if s == scheme or (s in keep and p not in (SKOS.broader, SKOS.narrower)
                           and not (p == SKOS.editorialNote and str(o).startswith((KIND_OF, NOT_UNDER)))):
            g.add((s, p, o))
    g.add((scheme, RDF.type, SKOS.ConceptScheme))
    for child, parent in parents.items():
        g.add((child, SKOS.broader, parent))
        g.add((parent, SKOS.narrower, child))
    for s in keep:
        if s not in parents:                         # nothing above it in this file: a top concept
            g.add((scheme, SKOS.hasTopConcept, s))
            g.add((s, SKOS.topConceptOf, scheme))
    return vocab.as_text(g, ns)


def link_by_names(pairs: list[tuple[str, str]]) -> int:
    """Place terms by name: (narrower, broader), as a SKOS file that is brought in says it. Pairs that would close a
    ring, or that name a term that is not there, are left out."""
    with lock:
        g = vocab._graph()
        terms = {URIRef(t["iri"]): t for t in vocab._terms(g)}
        names = _by_name(terms)
        n = 0
        for child, parent in pairs:
            s, p = names.get(vocab._key(child)), names.get(vocab._key(parent))
            if s is None or p is None or s == p or (s, SKOS.broader, None) in g or s in _above(_parents(g), p):
                continue
            g.add((s, SKOS.broader, p))
            n += 1
        if n:
            vocab._write(g, vocab.namespace(g))
        return n

