"""The vocabulary of a workspace: the words an organisation uses, before anyone models them.

The terms live in a SKOS file in the workspace, so they travel with Git like every other file. A workspace can have
several vocabulary files, each with a name the person gave it; one of them is the one being worked on, and
everything here reads and writes that one. The first is `vocabulary.ttl`. A term is a skos:Concept with a preferred label, a definition, other names, a source and a status (draft,
reviewed, approved). The app writes the file itself, always in the same order and layout, so a change to one
term changes only that term's lines. Statements it does not know about (for example broader and narrower) are
kept as they are."""

from __future__ import annotations

import difflib
import re
from datetime import datetime
import unicodedata

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DCTERMS, RDF, SKOS

from ontodesk.core import store
from ontodesk.core.store import ApiError, now_iso, lock
from ontodesk.versions import workspace as wsmod

FILE = "vocabulary.ttl"
STATUS = URIRef("http://www.w3.org/2003/06/sw-vocab-status/ns#term_status")       # a plain word: draft, reviewed, approved
STATES = ("draft", "reviewed", "approved")
DEFAULT_NS = "https://example.org/vocabulary/"
SUGGESTED = "Suggested by the assistant"           # an editorial note on a term the assistant proposed; gone once a person reviews it
LANG = "en"
_KNOWN = (RDF.type, SKOS.prefLabel, SKOS.definition, SKOS.altLabel, DCTERMS.source, STATUS, SKOS.inScheme)
_STATUS_NOTE = re.compile(r"^(?:Draft|Reviewed|Approved)(?: by .+?)? on \d{4}-\d{2}-\d{2}(?:\. .*)?$")       # who set the status and when, kept as a change note
_PREFIXES = {"skos": str(SKOS), "dcterms": str(DCTERMS), "vs": "http://www.w3.org/2003/06/sw-vocab-status/ns#",
             "rdf": str(RDF), "rdfs": "http://www.w3.org/2000/01/rdf-schema#", "owl": "http://www.w3.org/2002/07/owl#", "xsd": "http://www.w3.org/2001/XMLSchema#"}


def _root():
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "The vocabulary needs a workspace.")
    return store.WORKSPACE.root


# ---------------------------------------------------------------- several vocabulary files, one being worked on

_seen: dict = {}                       # path -> ((mtime, size), is a vocabulary)


def _is_vocabulary(path) -> bool:
    """A Turtle file is a vocabulary when it declares a SKOS concept scheme, as every file written here does."""
    try:
        st = path.stat()
        key = (st.st_mtime_ns, st.st_size)
        hit = _seen.get(str(path))
        if hit and hit[0] == key:
            return hit[1]
        with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
            head = fh.read(400_000)
        yes = bool(re.search(r"\ba\s+skos:ConceptScheme\b|core#ConceptScheme>", head))
        _seen[str(path)] = (key, yes)
        return yes
    except OSError:
        return False


def files() -> list[str]:
    """The vocabulary files of the workspace, by name."""
    root = _root()
    names = {i.name for i in store.WORKSPACE.files(max_age=0).values() if i.name.lower().endswith(".ttl") and _is_vocabulary(i.path)}
    if (root / FILE).is_file():
        names.add(FILE)                              # the first one counts even when it was written by hand without a scheme
    return sorted(names, key=str.lower)


def _choice():
    return _root() / wsmod.VERSIONS_DIR / "vocabulary.json"


def current() -> str:
    """The vocabulary file being worked on: the one chosen last; `vocabulary.ttl` when none was chosen or it is gone."""
    root = _root()
    try:
        import json
        name = json.loads(_choice().read_text(encoding="utf-8")).get("file")
        if isinstance(name, str) and name and (root / name).is_file():
            return name
    except (OSError, ValueError, AttributeError):
        pass
    if (root / FILE).is_file():
        return FILE
    have = files()
    return have[0] if have else FILE


def _remember(name: str) -> None:
    import json
    p = _choice()
    p.parent.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(p, json.dumps({"file": name}).encode("utf-8"))


def use(name: str) -> dict:
    """Work on another vocabulary file of the workspace."""
    if name not in files():
        raise ApiError(404, "not_found", "That vocabulary file is not in this workspace.")
    _remember(name)
    return listing()


def file_name(name) -> str:
    """The name a person typed for a new vocabulary file, as a plain file name ending in .ttl."""
    text = " ".join(str(name or "").split())
    if not re.fullmatch(r"[\w][\w .\-]{0,80}", text):
        raise ApiError(422, "bad_request", "Give the vocabulary file a plain name, such as bindery-terms.ttl.")
    return text if text.lower().endswith(".ttl") else text + ".ttl"


def create(name: str) -> dict:
    """A new, empty vocabulary file under the name the person gave; it becomes the one being worked on."""
    name = file_name(name)
    with lock:
        root = _root()
        if (root / name).exists():
            raise ApiError(409, "exists", f"{name} is already in this workspace.")
        stem = re.sub(r"[^a-z0-9]+", "-", name[:-4].lower()).strip("-") or "vocabulary"
        g = Graph()
        ns, _ = _start(g, f"https://example.org/{stem}/")      # each file has an address of its own for its terms
        wsmod.atomic_write(root / name, as_text(g, ns).encode("utf-8"))
        store.WORKSPACE.files(max_age=0)
        _remember(name)
    return listing()


def rename_file(name: str) -> dict:
    """Give the vocabulary file being worked on another name."""
    name = file_name(name)
    with lock:
        root = _root()
        old = current()
        if name == old:
            return listing()
        if not (root / old).is_file():
            raise ApiError(404, "not_found", "This vocabulary has no file yet. Add a term first.")
        if (root / name).exists():
            raise ApiError(409, "exists", f"{name} is already in this workspace.")
        try:
            (root / old).rename(root / name)
        except OSError as err:
            raise ApiError(500, "write_failed", f"Could not rename {old}: {err.strerror or err}") from err
        store.WORKSPACE.files(max_age=0)
        _remember(name)
    return listing()


def delete_file() -> dict:
    """Take the vocabulary file being worked on out of the workspace. It is moved to the trash of the workspace, not
    erased. Another vocabulary file is worked on after that; `vocabulary.ttl`, empty, when none is left."""
    with lock:
        root = _root()
        old = current()
        p = root / old
        kept = None
        if p.is_file():
            try:
                trash = root / wsmod.VERSIONS_DIR / "trash"
                trash.mkdir(parents=True, exist_ok=True)
                kept = trash / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{p.name}"
                p.rename(kept)
            except OSError as err:
                raise ApiError(500, "write_failed", f"Could not remove {old}: {err.strerror or err}") from err
        store.WORKSPACE.files(max_age=0)
        try:
            _choice().unlink(missing_ok=True)
        except OSError:
            pass
    return {**listing(), "removed": old, "kept": kept.relative_to(root).as_posix() if kept else None}


def choose(name) -> str:
    """Work on the vocabulary file of this name, making it when it is not there (for a draft or an import that says
    where its terms go). Nothing named: the one being worked on stays."""
    text = " ".join(str(name or "").split())
    if not text:
        return current()
    if text in files():
        _remember(text)
        return text
    return create(text)["file"]


def _path():
    """The vocabulary file being worked on."""
    return _root() / current()


def _graph() -> Graph:
    g = Graph()
    p = _path()
    if p.is_file():
        try:
            g.parse(data=p.read_text(encoding="utf-8-sig"), format="turtle")
        except Exception as err:
            raise ApiError(422, "bad_file", f"{current()} cannot be read as Turtle: {str(err).splitlines()[0][:200]}") from err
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
            "broader": sorted(str(o) for o in g.objects(s, SKOS.broader) if isinstance(o, URIRef)),
            "note": next((str(o) for o in g.objects(s, SKOS.changeNote) if _STATUS_NOTE.match(str(o))), "")}


def _who() -> str:
    """The name of the person at this computer, as Git knows it; empty when it is not set."""
    try:
        import subprocess
        got = subprocess.run(["git", "config", "user.name"], cwd=str(store.WORKSPACE.root), capture_output=True, text=True, timeout=5, check=False)      # noqa: S603, S607
        return " ".join(got.stdout.split())[:80] if got.returncode == 0 else ""
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def _note_status(g: Graph, s: URIRef, status: str, why: str = "") -> None:
    """Who set this status and when: one change note, replacing the one before."""
    for o in list(g.objects(s, SKOS.changeNote)):
        if _STATUS_NOTE.match(str(o)):
            g.remove((s, SKOS.changeNote, o))
    who = _who()
    g.add((s, SKOS.changeNote, Literal(f"{status.capitalize()}{' by ' + who if who else ''} on {now_iso()[:10]}" + (f". {why}" if why else ""), lang=LANG)))


def _may(term: dict, status: str, doubles: set[str]) -> str | None:
    """Why a term cannot get this status, or None when it can. A draft has no conditions."""
    if status == "draft":
        return None
    if not term["definition"].strip():
        return "it has no definition"
    if status == "approved" and term["iri"] in doubles:
        return "it may be the same as another term (see Find duplicates)"
    return None


def _concepts(g: Graph) -> list[URIRef]:
    return sorted({s for s in g.subjects(RDF.type, SKOS.Concept) if isinstance(s, URIRef)}, key=lambda s: str(s).lower())


def _terms(g: Graph) -> list[dict]:
    return sorted((_term(g, s) for s in _concepts(g)), key=lambda t: t["label"].lower())


def listing() -> dict:
    g = _graph()
    terms = _terms(g)
    doubles = _doubles(terms)
    for t in terms:
        t["duplicate"] = t["iri"] in doubles
    counts = {k: sum(1 for t in terms if t["status"] == k) for k in STATES}
    from ontodesk.core import places
    name = current()
    have = files()
    return {"file": name, "files": sorted({*have, name}, key=str.lower), "none": not have, "where": places.shown(_path()), "exists": _path().is_file(), "namespace": namespace(g), "terms": terms, "counts": counts,
            "undefined": sum(1 for t in terms if not t["definition"].strip()), "sources": sorted({t["source"] for t in terms if t["source"]}, key=str.lower)}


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
    wsmod.atomic_write(_path(), as_text(g, ns).encode("utf-8"))
    store.WORKSPACE.files(max_age=0)


def as_text(g: Graph, ns: str) -> str:
    """A vocabulary as Turtle, written the way the file is kept."""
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
    return text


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
        before = _term(g, s)
        why = ""
        if f["status"] != before["status"]:
            terms = [x if x["iri"] != iri else {**x, **f} for x in _terms(g)]
            no = _may({**before, **f}, f["status"], _doubles(terms))
            if no:
                raise ApiError(422, "not_ready", f"{f['label']} cannot be marked {f['status']}: {no}.")
        elif before["status"] == "approved" and (f["label"] != before["label"] or f["definition"] != before["definition"]):
            f["status"], why = "reviewed", "Changed after it was approved"       # what was agreed is no longer what stands there
        elif before["status"] != "draft" and not f["definition"]:
            f["status"], why = "draft", "Its definition was taken away"
        ns, scheme = _start(g, None)
        _set(g, s, f, scheme)
        if f["status"] != "draft":
            _reviewed(g, s)
        if f["status"] != before["status"]:
            _note_status(g, s, f["status"], why)
        _write(g, ns)
        return {**_term(g, s), "moved": why}


def remove(iris: list[str]) -> dict:
    with lock:
        g = _graph()
        gone = 0
        for iri in iris:
            s = URIRef(iri)
            if (s, RDF.type, SKOS.Concept) in g:
                above = [o for o in g.objects(s, SKOS.broader) if isinstance(o, URIRef) and o != s]
                for child in list(g.subjects(SKOS.broader, s)):      # its narrower terms move up to where it stood
                    for o in above[:1]:
                        if o != child:
                            g.add((child, SKOS.broader, o))
                g.remove((s, None, None))
                g.remove((None, None, s))            # nothing may still point at it (broader, narrower, related)
                gone += 1
        if gone:
            _write(g, namespace(g))
        return {"removed": gone}


def clear() -> dict:
    """Take every term out, and with the terms their trees. The address for terms stays as it is. What was there is
    kept as a copy in the workspace's trash, so a clearing by mistake can be put back by hand."""
    with lock:
        g = _graph()
        terms = _concepts(g)
        if not terms:
            return {"removed": 0, "kept": None}
        p = _path()
        kept = None
        try:
            trash = store.WORKSPACE.root / ".ontodesk" / "trash"
            trash.mkdir(parents=True, exist_ok=True)
            kept = trash / f"{p.stem}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.ttl"
            kept.write_bytes(p.read_bytes())
        except OSError:
            kept = None                              # no copy could be made: the clearing still goes on, Git and file versions remain
        ns = namespace(g)
        for s_ in terms:
            g.remove((s_, None, None))
            g.remove((None, None, s_))
        _write(g, ns)
        return {"removed": len(terms), "kept": kept.relative_to(store.WORKSPACE.root).as_posix() if kept else None}


def set_status(iris: list[str], status: str) -> dict:
    """Mark terms draft, reviewed or approved. A term that does not meet the conditions of the status is left as it
    is and named, with the reason."""
    if status not in STATES:
        raise ApiError(422, "bad_request", "The status is draft, reviewed or approved.")
    with lock:
        g = _graph()
        doubles = _doubles(_terms(g))
        n, refused = 0, []
        for iri in iris:
            s = URIRef(iri)
            if (s, RDF.type, SKOS.Concept) not in g:
                continue
            term = _term(g, s)
            no = _may(term, status, doubles)
            if no:
                refused.append({"iri": iri, "label": term["label"], "why": no})
                continue
            if term["status"] != status:
                g.remove((s, STATUS, None))
                g.add((s, STATUS, Literal(status)))
                _note_status(g, s, status)
            if status != "draft":
                _reviewed(g, s)
            n += 1
        if n:
            _write(g, namespace(g))
        return {"changed": n, "refused": refused}


# ---------------------------------------------------------------- the same term twice

def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower())


def _groups(terms: list[dict]) -> list[dict]:
    """Terms that look like one term: the same name apart from case and punctuation, a name that is another term's
    other name, or names that differ by a letter or two."""
    parent = list(range(len(terms)))
    why: dict[tuple[int, int], str] = {}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    keys = [_key(t["label"]) for t in terms]
    names = [{keys[i]} | {_key(a) for a in t["alt"]} for i, t in enumerate(terms)]
    for i in range(len(terms)):
        for j in range(i + 1, len(terms)):
            a, b = keys[i], keys[j]
            reason = None
            if a == b:
                reason = "the same name"
            elif names[i] & names[j]:
                reason = "one is listed as another name of the other"
            elif min(len(a), len(b)) >= 5 and abs(len(a) - len(b)) <= 3 and not (re.sub(r"\d+", "#", a) == re.sub(r"\d+", "#", b) and "#" in re.sub(r"\d+", "#", a)):
                # names that differ only in a number (Form 12, Form 13) are different things
                m = difflib.SequenceMatcher(None, a, b)
                if m.real_quick_ratio() >= 0.88 and m.quick_ratio() >= 0.88 and m.ratio() >= 0.88:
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
    return sorted(out, key=lambda g: g["terms"][0]["label"].lower())


def _doubles(terms: list[dict]) -> set[str]:
    return {t["iri"] for g in _groups(terms) for t in g["terms"]}


def duplicates() -> dict:
    return {"groups": _groups(listing()["terms"])}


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
        g.remove((k, SKOS.broader, k))               # two terms of which one stood under the other: the kept one does not stand under itself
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
    """One sheet of a spreadsheet for the import window: the sheet that is a glossary where there is one, else the
    first. Its heading row is found, so a title above it does not throw the columns off."""
    from ontodesk.core import sheets
    found = sheets.read(name, data)
    if not found:
        raise ApiError(422, "empty", "That file has no rows.")
    laid = [(s, sheets.layout(s["rows"])) for s in found]
    sheet, lay = next(((s, lay) for s, lay in laid if lay["header"] is not None and sheets.glossary_columns(lay["columns"], lay["body"])), laid[0])
    if lay["header"] is None:                         # no heading row to be found: the first row stands in for it
        rows0 = [r for r in sheet["rows"] if any(r)]
        lay = {"columns": [c or f"Column {i + 1}" for i, c in enumerate(rows0[0])], "body": rows0[1:]}
    columns = lay["columns"]
    total = len(lay["body"])
    rows = [columns, *lay["body"][:sheets.MAX_GLOSSARY_ROWS]]
    body = [dict(zip(columns, r + [""] * (len(columns) - len(r)))) for r in rows[1:]]
    facts = _column_facts(columns, body)
    by_header = _guess(columns)
    guess = _guess_by_values(columns, facts, dict(by_header))
    # a list of terms has a column of names and one of definitions. A sheet without them is a table of records:
    # its terms are what its columns are called, not what one column holds.
    glossary = "label" in by_header or ("label" in guess and "definition" in guess)
    if not glossary:
        guess = {}
    return {"kind": "table", "columns": columns, "facts": facts, "guess": guess, "looks": "glossary" if glossary else "records", "rows": body,
            "sheet": sheet["name"], "sheets": len(found), "total": total}


def _from_skos(data: bytes) -> dict:
    g = Graph()
    try:
        g.parse(data=data.decode("utf-8-sig"), format="turtle")
    except Exception as err:
        raise ApiError(422, "bad_file", f"That file cannot be read as Turtle: {str(err).splitlines()[0][:200]}") from err
    label = {str(s): _term(g, s)["label"] for s in _concepts(g)}
    terms = [{**{k: v for k, v in _term(g, s).items() if k in ("label", "definition", "alt", "source")},
              "broader": next((label[b] for b in _term(g, s)["broader"] if b in label), "")} for s in _concepts(g)]      # the tree comes along, by name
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
        from ontodesk.core import vocab_export
        if vocab_export.is_export(name, data):       # a workbook this app exported, come back: what it would change is shown
            return vocab_export.compare(name, data)
        return _from_table(name, data)
    # a document or plain text: the terms it defines itself, and phrases that look like terms (without a definition)
    from ontodesk.core import docs, nlp, termfind, termscan
    blocks = docs.blocks_of(name, data)
    try:
        got = [c for c in termscan.scan(blocks)["terms"] if not c["weak"]]
        terms = [{"label": c["name"], "definition": c["definition"], "alt": c["also"], "source": ""} for c in got]
        found = {"glossary": sum(1 for c in got if c["definition"]), "phrases": sum(1 for c in got if not c["definition"])}
    except nlp.Missing:                              # without the language parts: glossary lines and plain rules
        text = docs.as_text(blocks)
        try:
            terms = _from_text(text)["terms"]
        except ApiError:
            terms = []
        known = {_key(t["label"]) for t in terms}
        terms += [{"label": c["name"][:1].upper() + c["name"][1:], "definition": "", "alt": c["also"], "source": ""} for c in termfind.candidates(text, 80) if _key(c["name"]) not in known]
        found = {"glossary": len(known), "phrases": len(terms) - len(known)}
    if not terms:
        raise ApiError(422, "empty", "No terms found in that text. A glossary line reads like “Term: what it means”.")
    return {"kind": "terms", "terms": terms, "found": found}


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
    placed = 0
    pairs = [(str(raw.get("label") or ""), str(raw["broader"])) for raw in terms if raw.get("broader")]
    if pairs:                                        # a file that came with its tree: the terms are placed as it says
        from ontodesk.core import taxonomy
        placed = taxonomy.link_by_names(pairs)
    return {"added": added, "skipped": skipped, **({"placed": placed} if placed else {})}
