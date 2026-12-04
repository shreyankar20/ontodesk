"""The vocabulary of a workspace: the words an organisation uses, before anyone models them.

The terms live in one SKOS file, `vocabulary.ttl`, in the workspace, so they travel with Git like every other
file. A term is a skos:Concept with a preferred label, a definition, other names, a source and a status (draft,
reviewed, approved). The app writes the file itself, always in the same order and layout, so a change to one
term changes only that term's lines. Statements it does not know about (for example broader and narrower) are
kept as they are."""

from __future__ import annotations

import csv
import difflib
import io
import re
import unicodedata

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DCTERMS, RDF, SKOS

from ontodesk.core import store
from ontodesk.core.store import ApiError, lock
from ontodesk.versions import workspace as wsmod

FILE = "vocabulary.ttl"
STATUS = URIRef("http://www.w3.org/2003/06/sw-vocab-status/ns#term_status")       # a plain word: draft, reviewed, approved
STATES = ("draft", "reviewed", "approved")
DEFAULT_NS = "https://example.org/vocabulary/"
SUGGESTED = "Suggested by the assistant"           # an editorial note on a term the assistant proposed; gone once a person reviews it
LANG = "en"
_KNOWN = (RDF.type, SKOS.prefLabel, SKOS.definition, SKOS.altLabel, DCTERMS.source, STATUS, SKOS.inScheme)
_PREFIXES = {"skos": str(SKOS), "dcterms": str(DCTERMS), "vs": "http://www.w3.org/2003/06/sw-vocab-status/ns#",
             "rdf": str(RDF), "rdfs": "http://www.w3.org/2000/01/rdf-schema#", "owl": "http://www.w3.org/2002/07/owl#", "xsd": "http://www.w3.org/2001/XMLSchema#"}


def _path():
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "The vocabulary needs a workspace.")
    return store.WORKSPACE.root / FILE


def _graph() -> Graph:
    g = Graph()
    p = _path()
    if p.is_file():
        try:
            g.parse(data=p.read_text(encoding="utf-8-sig"), format="turtle")
        except Exception as err:
            raise ApiError(422, "bad_file", f"{FILE} cannot be read as Turtle: {str(err).splitlines()[0][:200]}") from err
    return g


def _scheme(g: Graph) -> URIRef | None:
    return next((s for s in g.subjects(RDF.type, SKOS.ConceptScheme) if isinstance(s, URIRef)), None)


def namespace(g: Graph | None = None) -> str:
    """Where new terms get their address: the vocabulary's own address, with / at the end."""
    g = g if g is not None else _graph()
    scheme = _scheme(g)
    if scheme is not None:
        text = str(scheme)
        return text if text.endswith(("/", "#")) else text + "/"
    return DEFAULT_NS


def _text(g: Graph, s, p) -> str:
    vals = sorted(g.objects(s, p), key=lambda o: (getattr(o, "language", None) != LANG, str(o)))
    return str(vals[0]) if vals else ""


def _term(g: Graph, s: URIRef) -> dict:
    status = _text(g, s, STATUS)
    return {"iri": str(s), "label": _text(g, s, SKOS.prefLabel) or re.split(r"[#/]", str(s))[-1], "definition": _text(g, s, SKOS.definition),
            "alt": sorted({str(o) for o in g.objects(s, SKOS.altLabel)}, key=str.lower), "source": _text(g, s, DCTERMS.source),
            "status": status if status in STATES else "draft", "suggested": any(str(o).startswith(SUGGESTED) for o in g.objects(s, SKOS.editorialNote)),
            "broader": sorted(str(o) for o in g.objects(s, SKOS.broader) if isinstance(o, URIRef))}


def _concepts(g: Graph) -> list[URIRef]:
    return sorted({s for s in g.subjects(RDF.type, SKOS.Concept) if isinstance(s, URIRef)}, key=lambda s: str(s).lower())


def listing() -> dict:
    g = _graph()
    terms = sorted((_term(g, s) for s in _concepts(g)), key=lambda t: t["label"].lower())
    counts = {k: sum(1 for t in terms if t["status"] == k) for k in STATES}
    return {"file": FILE, "exists": _path().is_file(), "namespace": namespace(g), "terms": terms, "counts": counts,
            "undefined": sum(1 for t in terms if not t["definition"].strip())}


# ---------------------------------------------------------------- writing the file

def _name(iri: str, ns: str) -> str:
    local = iri[len(ns):] if iri.startswith(ns) else ""
    return ":" + local if local and re.fullmatch(r"[A-Za-z_][\w\-]*", local) else f"<{iri}>"


def _node(o, ns: str, g: Graph) -> str:
    if isinstance(o, URIRef):
        text = str(o)
        if text.startswith(ns):
            return _name(text, ns)
        for pfx, base in _PREFIXES.items():
            if text.startswith(base) and re.fullmatch(r"[A-Za-z_][\w\-]*", text[len(base):]):
                return f"{pfx}:{text[len(base):]}"
        return f"<{text}>"
    return o.n3()


def _write(g: Graph, ns: str) -> None:
    """The whole file, terms in the order of their addresses, each with its statements in a fixed order."""
    scheme = _scheme(g) or URIRef(ns.rstrip("/#") or ns)
    g.add((scheme, RDF.type, SKOS.ConceptScheme))
    lines = [f"@prefix : <{ns}> ."] + [f"@prefix {p}: <{b}> ." for p, b in _PREFIXES.items() if p in ("skos", "dcterms", "vs")]
    used = {p for p in _PREFIXES if p not in ("skos", "dcterms", "vs")}
    body = []
    order = {p: i for i, p in enumerate(_KNOWN)}

    def block(s) -> str:
        rows = sorted(g.predicate_objects(s), key=lambda po: (order.get(po[0], 99), str(po[0]), str(po[1]).lower()))
        parts = [f"{'a' if p == RDF.type else _node(p, ns, g)} {_node(o, ns, g)}" for p, o in rows]
        return f"{_node(s, ns, g)} " + " ;\n    ".join(parts) + " ."
    subjects = [scheme] + [s for s in _concepts(g) if s != scheme]
    rest = sorted({s for s in g.subjects() if isinstance(s, URIRef) and s not in set(subjects)}, key=str)
    for s in subjects + rest:
        body.append(block(s))
    text = "\n".join(lines) + "\n"
    for p in sorted(used):
        if f"{p}:" in "\n".join(body):
            text += f"@prefix {p}: <{_PREFIXES[p]}> .\n"
    text += "\n" + "\n\n".join(body) + "\n"
    wsmod.atomic_write(_path(), text.encode("utf-8"))
    store.WORKSPACE.files(max_age=0)


def _slug(label: str) -> str:
    text = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", text)
    slug = "".join(w[:1].upper() + w[1:] for w in words) or "Term"
    return slug if slug[0].isalpha() else "T" + slug


def _clean(fields: dict) -> dict:
    label = " ".join(str(fields.get("label") or "").split())
    if not label:
        raise ApiError(422, "bad_request", "Give the term a name.")
    status = fields.get("status") or "draft"
    if status not in STATES:
        raise ApiError(422, "bad_request", "The status is draft, reviewed or approved.")
    alt = fields.get("alt") or []
    if isinstance(alt, str):
        alt = re.split(r"[;,\n]", alt)
    alt = sorted({" ".join(str(a).split()) for a in alt if _key(str(a)) and _key(str(a)) != _key(label)}, key=str.lower)      # the name itself, written differently, is no other name
    return {"label": label, "definition": str(fields.get("definition") or "").strip(), "alt": alt, "source": str(fields.get("source") or "").strip(), "status": status}


def _set(g: Graph, s: URIRef, f: dict, scheme: URIRef) -> None:
    for p in (SKOS.prefLabel, SKOS.definition, SKOS.altLabel, DCTERMS.source, STATUS):
        g.remove((s, p, None))
    g.add((s, RDF.type, SKOS.Concept))
    g.add((s, SKOS.inScheme, scheme))
    g.add((s, SKOS.prefLabel, Literal(f["label"], lang=LANG)))
    if f["definition"]:
        g.add((s, SKOS.definition, Literal(f["definition"], lang=LANG)))
    for a in f["alt"]:
        g.add((s, SKOS.altLabel, Literal(a, lang=LANG)))
    if f["source"]:
        g.add((s, DCTERMS.source, Literal(f["source"])))
    g.add((s, STATUS, Literal(f["status"])))


def _reviewed(g: Graph, s: URIRef) -> None:
    for o in list(g.objects(s, SKOS.editorialNote)):
        if str(o).startswith(SUGGESTED):
            g.remove((s, SKOS.editorialNote, o))


def _start(g: Graph, ns: str | None) -> tuple[str, URIRef]:
    """The address of the vocabulary. It is fixed when the first term is added and stays as it is afterwards."""
    scheme = _scheme(g)
    if scheme is None:
        ns = (ns or DEFAULT_NS).strip()
        if not re.fullmatch(r"[a-z][a-z0-9+.\-]*:[^\s<>\"{}|\\^`]+", ns, re.I):
            raise ApiError(422, "bad_request", "The address for terms must be a full web address, for example https://example.org/vocabulary/")
        ns = ns if ns.endswith(("/", "#")) else ns + "/"
        scheme = URIRef(ns.rstrip("/#"))
        g.add((scheme, RDF.type, SKOS.ConceptScheme))
        g.add((scheme, SKOS.prefLabel, Literal("Vocabulary", lang=LANG)))
        return ns, scheme
    return namespace(g), scheme


def _free(g: Graph, ns: str, label: str) -> URIRef:
    base, n = _slug(label), 1
    while (URIRef(ns + (base if n == 1 else f"{base}{n}")), None, None) in g:
        n += 1
    return URIRef(ns + (base if n == 1 else f"{base}{n}"))


def add(fields: dict, ns: str | None = None) -> dict:
    with lock:
        g = _graph()
        ns, scheme = _start(g, ns)
        f = _clean(fields)
        clash = next((t for t in (_term(g, s) for s in _concepts(g)) if t["label"].lower() == f["label"].lower()), None)
        if clash:
            raise ApiError(409, "exists", f"There is already a term called {clash['label']}.")
        s = _free(g, ns, f["label"])
        _set(g, s, f, scheme)
        _write(g, ns)
        return _term(g, s)


def update(iri: str, fields: dict) -> dict:
    with lock:
        g = _graph()
        s = URIRef(iri)
        if (s, RDF.type, SKOS.Concept) not in g:
            raise ApiError(404, "not_found", "That term is not in the vocabulary (any more).")
        f = _clean({**_term(g, s), **{k: v for k, v in fields.items() if v is not None}})
        clash = next((t for t in (_term(g, x) for x in _concepts(g) if x != s) if t["label"].lower() == f["label"].lower()), None)
        if clash:
            raise ApiError(409, "exists", f"There is already a term called {clash['label']}.")
        ns, scheme = _start(g, None)
        _set(g, s, f, scheme)
        if f["status"] != "draft":
            _reviewed(g, s)
        _write(g, ns)
        return _term(g, s)


def remove(iris: list[str]) -> dict:
    with lock:
        g = _graph()
        gone = 0
        for iri in iris:
            s = URIRef(iri)
            if (s, RDF.type, SKOS.Concept) in g:
                g.remove((s, None, None))
                g.remove((None, None, s))            # nothing may still point at it (broader, narrower, related)
                gone += 1
        if gone:
            _write(g, namespace(g))
        return {"removed": gone}


def set_status(iris: list[str], status: str) -> dict:
    if status not in STATES:
        raise ApiError(422, "bad_request", "The status is draft, reviewed or approved.")
    with lock:
        g = _graph()
        n = 0
        for iri in iris:
            s = URIRef(iri)
            if (s, RDF.type, SKOS.Concept) in g:
                g.remove((s, STATUS, None))
                g.add((s, STATUS, Literal(status)))
                if status != "draft":
                    _reviewed(g, s)
                n += 1
        if n:
            _write(g, namespace(g))
        return {"changed": n}


# ---------------------------------------------------------------- the same term twice

def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower())


def duplicates() -> dict:
    """Terms that look like one term: the same name apart from case and punctuation, a name that is another term's
    other name, or names that differ by a letter or two."""
    terms = listing()["terms"]
    parent = list(range(len(terms)))
    why: dict[tuple[int, int], str] = {}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    names = [{_key(t["label"])} | {_key(a) for a in t["alt"]} for t in terms]
    for i in range(len(terms)):
        for j in range(i + 1, len(terms)):
            a, b = _key(terms[i]["label"]), _key(terms[j]["label"])
            reason = None
            if a == b:
                reason = "the same name"
            elif names[i] & names[j]:
                reason = "one is listed as another name of the other"
            elif min(len(a), len(b)) >= 5 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.88:
                reason = "names that differ by a letter or two"
            if reason:
                why[(i, j)] = reason
                parent[find(j)] = find(i)
    groups: dict[int, list[int]] = {}
    for i in range(len(terms)):
        groups.setdefault(find(i), []).append(i)
    out = []
    for members in groups.values():
        if len(members) > 1:
            reasons = sorted({r for (i, j), r in why.items() if i in members and j in members})
            out.append({"why": "; ".join(reasons), "terms": [terms[i] for i in members]})
    return {"groups": sorted(out, key=lambda g: g["terms"][0]["label"].lower())}


def merge(keep: str, drop: list[str]) -> dict:
    """Several terms become one: the kept term takes the others' names as other names, and a definition or source
    where it has none. What pointed at the others points at the kept one."""
    with lock:
        g = _graph()
        k = URIRef(keep)
        if (k, RDF.type, SKOS.Concept) not in g:
            raise ApiError(404, "not_found", "The term to keep is not in the vocabulary.")
        kept = _term(g, k)
        for iri in drop:
            d = URIRef(iri)
            if d == k or (d, RDF.type, SKOS.Concept) not in g:
                continue
            t = _term(g, d)
            kept["alt"] = sorted({*kept["alt"], t["label"], *t["alt"]} - {kept["label"]}, key=str.lower)
            kept["definition"] = kept["definition"] or t["definition"]
            kept["source"] = kept["source"] or t["source"]
            for s, p in list(g.subject_predicates(d)):
                g.remove((s, p, d))
                if s != k:
                    g.add((s, p, k))
            for p, o in list(g.predicate_objects(d)):
                if p not in _KNOWN and o != k:
                    g.add((k, p, o))
            g.remove((d, None, None))
        ns, scheme = _start(g, None)
        _set(g, k, _clean(kept), scheme)
        _write(g, ns)
        return _term(g, k)


# ---------------------------------------------------------------- bringing terms in

_COLS = {"label": ("term", "name", "label", "preflabel", "preferredlabel", "concept", "word", "begriff", "bezeichnung"),
         "definition": ("definition", "description", "meaning", "explanation", "beschreibung"),
         "alt": ("synonym", "synonyms", "alias", "aliases", "altlabel", "alsocalled", "othernames", "abbreviation", "acronym"),
         "source": ("source", "reference", "origin", "quelle")}


def _guess(columns: list[str]) -> dict:
    out = {}
    for field, words in _COLS.items():
        hit = next((c for c in columns if _key(c) in words), None) or next((c for c in columns if any(w in _key(c) for w in words)), None)
        if hit and hit not in out.values():
            out[field] = hit
    return out


def _column_facts(columns: list[str], rows: list[dict]) -> dict:
    """Per column: how many different values, how long they are, and a few of them. Tells a column of names from a
    column that repeats one code, and a column of sentences from either."""
    facts = {}
    for c in columns:
        vals = [r.get(c, "") for r in rows if r.get(c, "").strip()]
        distinct = list(dict.fromkeys(vals))
        wordy = sum(1 for v in vals if re.search(r"[A-Za-z]", v) and not re.fullmatch(r"[\d\s.,:/\-]+", v))
        # a column of people: e-mail addresses among its values, or a heading that says so. Names alone cannot be told from terms.
        mails = sum(1 for v in distinct if re.search(r"[\w.\-]+@[\w\-]+\.\w+", v))
        people = (bool(distinct) and mails / len(distinct) >= 0.25) or bool(re.search(r"\b(owner|contact|poc|responsible|assessor|approver|manager|reviewer|e-?mail|person|employee|user)\b", c.lower()))
        facts[c] = {"filled": len(vals), "distinct": len(distinct), "length": round(sum(len(v) for v in vals) / len(vals)) if vals else 0,
                    "people": people,
                    "wordy": wordy / len(vals) if vals else 0, "sample": [v[:60] for v in distinct[:3]]}
    return facts


def _guess_by_values(columns: list[str], facts: dict, out: dict) -> dict:
    """Where the headers do not say it: names are short, wordy and mostly different; a definition is the longest text."""
    free = [c for c in columns if c not in out.values()]
    if "label" not in out:
        names = [c for c in free if facts[c]["filled"] and facts[c]["wordy"] >= 0.8 and 2 <= facts[c]["length"] <= 60 and not facts[c]["people"]
                 and facts[c]["distinct"] / facts[c]["filled"] >= 0.6]
        best = max(names, key=lambda c: (facts[c]["distinct"] / facts[c]["filled"] >= 0.6, -abs(facts[c]["length"] - 18), facts[c]["distinct"]), default=None)
        if best:
            out["label"] = best
        free = [c for c in free if c != out.get("label")]
    if "definition" not in out:
        texts = [c for c in free if facts[c]["length"] >= 35 and facts[c]["wordy"] >= 0.8]
        if texts:
            out["definition"] = max(texts, key=lambda c: facts[c]["length"])
    return out


def _from_table(name: str, data: bytes) -> dict:
    if name.lower().endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl
        except ImportError as err:
            raise ApiError(501, "missing", "Reading Excel files needs the data extras of the app.") from err
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            rows = [[("" if v is None else str(v)).strip() for v in r] for r in wb.worksheets[0].iter_rows(values_only=True)]
        finally:
            wb.close()
    else:
        text = data.decode("utf-8-sig", "replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)]
    rows = [r for r in rows if any(r)]
    if not rows:
        raise ApiError(422, "empty", "That file has no rows.")
    columns, seen = [], set()
    for i, c in enumerate(rows[0]):                 # every column needs a name of its own
        name = c or f"Column {i + 1}"
        while name in seen:
            name += " (2)"
        seen.add(name)
        columns.append(name)
    body = [dict(zip(columns, r + [""] * (len(columns) - len(r)))) for r in rows[1:2001]]
    facts = _column_facts(columns, body)
    by_header = _guess(columns)
    guess = _guess_by_values(columns, facts, dict(by_header))
    # a list of terms has a column of names and one of definitions. A sheet without them is a table of records:
    # its terms are what its columns are called, not what one column holds.
    glossary = "label" in by_header or ("label" in guess and "definition" in guess)
    if not glossary:
        guess = {}
    return {"kind": "table", "columns": columns, "facts": facts, "guess": guess, "looks": "glossary" if glossary else "records", "rows": body}


def _from_skos(data: bytes) -> dict:
    g = Graph()
    try:
        g.parse(data=data.decode("utf-8-sig"), format="turtle")
    except Exception as err:
        raise ApiError(422, "bad_file", f"That file cannot be read as Turtle: {str(err).splitlines()[0][:200]}") from err
    terms = [{k: v for k, v in _term(g, s).items() if k in ("label", "definition", "alt", "source")} for s in _concepts(g)]
    if not terms:
        raise ApiError(422, "empty", "That file holds no SKOS concepts.")
    return {"kind": "terms", "terms": terms}


_GLOSS = re.compile(r"^\s*(?:[-*•\d.)]+\s*)?(?P<label>[^\s:–—=][^:–—=\n]{1,70}?)\s*(?::|\s[–—-]\s|\s=\s|\smeans\s|\sis defined as\s|\srefers to\s)\s*(?P<definition>\S.{3,})$", re.I)


def _from_text(text: str) -> dict:
    """Glossary lines: `Term: what it means`, `Term – what it means`, `Term means …`. One term per line."""
    terms, seen = [], set()
    for line in text.splitlines():
        m = _GLOSS.match(line)
        if not m:
            continue
        label = " ".join(m.group("label").split()).strip("\"'“”")
        if len(label.split()) > 6 or _key(label) in seen or not _key(label):
            continue
        seen.add(_key(label))
        terms.append({"label": label, "definition": m.group("definition").strip(), "alt": [], "source": ""})
    if not terms:
        raise ApiError(422, "empty", "No glossary lines found. A line reads like “Term: what it means”.")
    return {"kind": "terms", "terms": terms}


def read_import(name: str, data: bytes) -> dict:
    """What a file or pasted text would bring in, before anything is added."""
    low = name.lower()
    if low.endswith((".ttl", ".turtle", ".n3", ".nt")):
        return _from_skos(data)
    if low.endswith((".csv", ".tsv", ".xlsx", ".xlsm")):
        return _from_table(name, data)
    # a document or plain text: glossary lines, and phrases that look like terms (without a definition)
    from ontodesk.core import docs, termfind
    text = docs.text_of(name, data)
    try:
        terms = _from_text(text)["terms"]
    except ApiError:
        terms = []
    known = {_key(t["label"]) for t in terms}
    terms += [{"label": c["name"][:1].upper() + c["name"][1:], "definition": "", "alt": c["also"], "source": ""} for c in termfind.candidates(text, 80) if _key(c["name"]) not in known]
    if not terms:
        raise ApiError(422, "empty", "No terms found in that text. A glossary line reads like “Term: what it means”.")
    return {"kind": "terms", "terms": terms, "found": {"glossary": len(known), "phrases": len(terms) - len(known)}}


def bring_in(terms: list[dict], ns: str | None = None, source: str = "") -> dict:
    """Add the given terms. A term whose name is already there is left as it is and counted."""
    with lock:
        g = _graph()
        ns, scheme = _start(g, ns)
        have = {_key(t["label"]) for t in (_term(g, s) for s in _concepts(g))}
        added = skipped = 0
        for raw in terms:
            try:
                f = _clean({**raw, "status": "draft", "source": raw.get("source") or source})
            except ApiError:
                continue
            if _key(f["label"]) in have:
                skipped += 1
                continue
            have.add(_key(f["label"]))
            node = _free(g, ns, f["label"])
            _set(g, node, f, scheme)
            if raw.get("note"):
                g.add((node, SKOS.editorialNote, Literal(str(raw["note"]), lang=LANG)))
            added += 1
        if added:
            _write(g, ns)
        return {"added": added, "skipped": skipped}
