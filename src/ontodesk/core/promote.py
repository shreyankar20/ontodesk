"""From the vocabulary to an ontology: terms become classes (or properties, or individuals), and the taxonomy becomes
the class hierarchy.

A term is a word with a meaning; a class is a statement an ontology tool and a reasoner work with. The step writes
ordinary OWL into an ontology file of the workspace:

    term                       ->  owl:Class (or a property, or an individual)
    its name                   ->  rdfs:label
    its definition             ->  skos:definition
    its other names            ->  skos:altLabel
    its broader term           ->  rdfs:subClassOf, where the person says the narrower term is a kind of the broader
    the term itself            ->  prov:wasDerivedFrom, the link back from the class to the term

Nothing is decided for the person: which terms go in, what kind each is, and which "stands under" means "is a kind
of" are shown first and written only as confirmed. A term that already has its class is left alone, so the step can
be run again as the vocabulary grows."""
from __future__ import annotations

import re
from pathlib import Path

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from ontodesk.core import store, vocab
from ontodesk.core.store import ApiError, lock, now_iso
from ontodesk.versions import workspace as wsmod

PROV_FROM = URIRef("http://www.w3.org/ns/prov#wasDerivedFrom")
KINDS = {"class": OWL.Class, "object": OWL.ObjectProperty, "data": OWL.DatatypeProperty, "individual": OWL.NamedIndividual}
_PREFIXES = {"owl": str(OWL), "rdfs": str(RDFS), "skos": str(SKOS), "prov": "http://www.w3.org/ns/prov#", "rdf": str(RDF), "xsd": "http://www.w3.org/2001/XMLSchema#"}
_MAX_BYTES = 8 * 1024 * 1024
# a term that names a value of something, not a kind of thing: "the date on which …", "the number of …", "Due date", "Fälligkeitsdatum".
# With "the": "the date on which a volume is due" is one value of a loan; "a sum of money a reader owes" describes a kind of thing.
_VALUE_DEF = re.compile(r"^(?:the |der |die |das )(?:date|time|day|number|amount|count|sum|total|rate|percentage|share|price|cost|length|duration|period of time|"
                        r"name|code|identifier|address|datum|zeitpunkt|tag|anzahl|betrag|summe|satz|anteil|preis|dauer|zeitraum|name|kennung|nummer)\b", re.I)
_VALUE_NAME = re.compile(r"(?:\b(?:date|time|number|amount|count|rate|price|code|name|identifier|address|duration|length)|datum|anzahl|betrag|nummer|dauer|preis|kennung|name)$", re.I)


def _ontology_files() -> list[dict]:
    out = []
    if store.WORKSPACE.root is None:
        return out
    mine = set(vocab.files())
    for info in store.WORKSPACE.files(max_age=0).values():
        if info.name in mine or not info.name.lower().endswith(".ttl"):
            continue
        m = store.file_summary(info)
        out.append({"id": info.id, "name": info.name, "path": info.path, "writable": bool(m.get("writable")), "why": m.get("readonlyReason") or "", "unsaved": bool(m.get("dirty"))})
    return out


def _made() -> dict[str, dict]:
    """The classes and properties the workspace already holds for terms: by the link back, and by the same name."""
    linked, named = {}, {}
    for f in _ontology_files():
        try:
            if f["path"].stat().st_size > _MAX_BYTES:
                continue
            g = Graph().parse(data=f["path"].read_text(encoding="utf-8-sig"), format="turtle")
        except Exception:                             # noqa: BLE001  (a file that cannot be read holds nothing for this purpose)
            continue
        for kind, cls in KINDS.items():
            for s in g.subjects(RDF.type, cls):
                if not isinstance(s, URIRef):
                    continue
                entry = {"iri": str(s), "kind": kind, "file": f["name"]}
                for o in g.objects(s, PROV_FROM):
                    linked.setdefault(str(o), entry)
                labels = [str(o) for p in (RDFS.label, SKOS.prefLabel) for o in g.objects(s, p)]
                local = re.split(r"[#/]", str(s))[-1]
                for name in [*labels, local, re.sub(r"(?<=[a-z])(?=[A-Z])", " ", local)]:
                    named.setdefault(vocab._key(name), entry)
    return {"linked": linked, "named": named}


_count_cache: dict = {"key": None, "n": 0}


def linked_count() -> int:
    """How many terms have a class or property made from them. Read again only when an ontology file changed."""
    key = []
    for f in _ontology_files():
        try:
            st = f["path"].stat()
            key.append((f["name"], st.st_mtime_ns, st.st_size))
        except OSError:
            continue
    try:
        key.append(("vocabulary", vocab.current(), vocab._path().stat().st_mtime_ns))
    except (OSError, ApiError):
        pass
    key = tuple(key)
    if _count_cache["key"] != key:
        try:
            have = {t["iri"] for t in vocab.listing()["terms"]}
        except ApiError:
            have = set()
        _count_cache.update(key=key, n=sum(1 for iri in _made()["linked"] if iri in have))
    return _count_cache["n"]


def links() -> dict[str, dict]:
    """term address -> the class or property made from it, for the export."""
    return _made()["linked"]


def guess(term: dict) -> str:
    """What a term most likely becomes. A class unless it names a value: then a data property."""
    definition = term["definition"].strip()
    if _VALUE_DEF.match(definition):
        return "data"
    # the name alone ("Due date", "Postal code") counts only where the definition does not say otherwise: "Application
    # code: software logic that …" describes a kind of thing, whatever its name ends with
    if _VALUE_NAME.search(term["label"]) and len(term["label"].split()) <= 3 and (not definition or re.match(r"^(?:the|der|die|das)\s", definition, re.I)):
        return "data"
    return "class"


TYPES = {"text": "string", "number": "decimal", "whole number": "integer", "date": "date", "date and time": "dateTime", "yes or no": "boolean"}


def guess_type(term: dict) -> str:
    """The kind of value a term most likely holds, from its name and the opening of its definition."""
    text = (term["label"] + " " + term["definition"][:60]).lower()
    if re.search(r"\b(?:date and time|time stamp|timestamp|zeitpunkt|zeitstempel)\b", text):
        return "date and time"
    if re.search(r"\b(?:date|day|datum|tag)\b|datum\b", text):
        return "date"
    if re.search(r"\b(?:number of|count|anzahl)\b", text):
        return "whole number"
    if re.search(r"\b(?:amount|sum|total|rate|percentage|share|price|cost|length|duration|betrag|summe|satz|anteil|preis|dauer)\b", text):
        return "number"
    return "text"


def default_namespace() -> str:
    ns = vocab.namespace()
    base = re.sub(r"(?:vocabulary|vocab|terms|glossary)/?$", "", ns.rstrip("#/"), flags=re.I).rstrip("/")
    return (base or ns.rstrip("#/")) + "/ontology#"


def plan(iris: list[str] | None = None) -> dict:
    """What "Add to ontology" would do, for the person to go through: the terms with the kind proposed for each and
    whether they are in an ontology already, the pairs that could become "is a subclass of", and where it can go."""
    listing = vocab.listing()
    terms = listing["terms"]
    if iris:
        want = set(iris)
        terms = [t for t in terms if t["iri"] in want]
    made = _made()
    label = {t["iri"]: t["label"] for t in listing["terms"]}
    rows = []
    for t in terms:
        there = made["linked"].get(t["iri"])
        same = None if there else made["named"].get(vocab._key(t["label"]))
        rows.append({"iri": t["iri"], "label": t["label"], "definition": t["definition"], "status": t["status"], "kind": guess(t), "valueType": guess_type(t),
                     "there": there, "sameName": same, "broader": next(({"iri": b, "label": label[b]} for b in t["broader"] if b in label), None)})
    files = [{"id": f["id"], "name": f["name"], "writable": f["writable"] and not f["unsaved"],
              "why": "It has unsaved changes: save or discard them first." if f["unsaved"] else f["why"]} for f in _ontology_files()]
    return {"terms": rows, "files": files, "types": list(TYPES), "namespace": default_namespace(), "newName": "ontology.ttl" if not any(f["name"] == "ontology.ttl" for f in files) else "ontology-from-vocabulary.ttl",
            "counts": {k: sum(1 for t in listing["terms"] if t["status"] == k) for k in vocab.STATES}}


def _local(label: str, kind: str) -> str:
    slug = vocab._slug(label)
    return slug if kind in ("class", "individual") else slug[:1].lower() + slug[1:]      # Loan, dueDate


def _lit(text: str) -> str:
    return Literal(text, lang=vocab.LANG).n3()


def _target(target: dict) -> tuple[Path, str, str, bool]:
    """(the file, its text so far, the address new terms get, whether the file is new)."""
    root = store.WORKSPACE.root
    if root is None:
        raise ApiError(400, "no_workspace", "Adding to an ontology needs a workspace.")
    if target.get("file"):
        f = next((x for x in _ontology_files() if x["id"] == target["file"]), None)
        if f is None:
            raise ApiError(404, "not_found", "That file is not in the workspace (any more).")
        if not f["writable"]:
            raise ApiError(403, "read_only", f"{f['name']} cannot be changed: {f['why'] or 'it is read-only'}")
        if f["unsaved"]:
            raise ApiError(409, "unsaved", f"{f['name']} has unsaved changes. Save or discard them first.")
        text = f["path"].read_text(encoding="utf-8-sig")
        try:
            g = Graph().parse(data=text, format="turtle")
        except Exception as err:
            raise ApiError(422, "bad_file", f"{f['name']} cannot be read as Turtle: {str(err).splitlines()[0][:160]}") from err
        ns = next((str(n) for p, n in g.namespaces() if p == ""), None)
        if not ns:                                    # no default prefix: the address of the ontology itself, with #
            onto = next((s for s in g.subjects(RDF.type, OWL.Ontology) if isinstance(s, URIRef)), None)
            ns = (str(onto).rstrip("#/") + "#") if onto is not None else (target.get("namespace") or default_namespace())
        return f["path"], text, ns, False
    name = " ".join(str(target.get("new") or "").split())
    if not re.fullmatch(r"[\w][\w .\-]{0,80}", name):
        raise ApiError(422, "bad_request", "Give the new file a plain name, such as ontology.ttl.")
    name = name if name.lower().endswith(".ttl") else name + ".ttl"
    if name in vocab.files():
        raise ApiError(422, "bad_request", f"{name} is a vocabulary file. Give the ontology another name.")
    path = root / name
    if path.exists():
        raise ApiError(409, "exists", f"{name} is already in the workspace. Pick it as the file to add to, or give another name.")
    ns = (target.get("namespace") or default_namespace()).strip()
    if not re.fullmatch(r"[a-z][a-z0-9+.\-]*:[^\s<>\"{}|\\^`]+", ns, re.I):
        raise ApiError(422, "bad_request", "The address for the ontology must be a full web address, for example https://example.org/ontology#")
    ns = ns if ns.endswith(("#", "/")) else ns + "#"
    return path, "", ns, True


def write(items: list[dict], pairs: list[dict], target: dict) -> dict:
    """Write the confirmed terms into the ontology file. `items`: {iri, kind} per term (kind: class, object, data,
    individual); `pairs`: {child, parent} for every "is a subclass of" the person confirmed. A property may say what
    it belongs to (`of`: the term of a class) and what it leads to: `to`, the term of a class, for a property to
    another thing; `valueType` (text, number, date …) for a property with a value. An individual may say which class
    it is one of (`of`)."""
    with lock:
        path, text, ns, new = _target(target)
        terms = {t["iri"]: t for t in vocab.listing()["terms"]}
        made = _made()
        have = Graph()
        if text:
            have.parse(data=text, format="turtle")
        address: dict[str, str] = {iri: e["iri"] for iri, e in made["linked"].items()}      # terms that have their class: for subclass links to them
        blocks, added, skipped = [], [], []
        taken = {str(s) for s in have.subjects() if isinstance(s, URIRef)}
        chosen = []
        for it in items or []:
            t, kind = terms.get(str(it.get("iri") or "")), str(it.get("kind") or "class")
            if t is None or kind not in KINDS:
                continue
            if t["iri"] in made["linked"]:
                skipped.append({"label": t["label"], "why": f"it is in {made['linked'][t['iri']]['file']} already"})
                continue
            base, n = _local(t["label"], kind), 1
            while ns + (base if n == 1 else f"{base}{n}") in taken:      # a name that is taken: the term gets its own, and the person sees it
                n += 1
            iri = ns + (base if n == 1 else f"{base}{n}")
            taken.add(iri)
            address[t["iri"]] = iri
            chosen.append((t, kind, iri, n > 1, it))
        up = {str(p.get("child")): str(p.get("parent")) for p in pairs or []}

        def name(iri: str) -> str:
            local = iri[len(ns):] if iri.startswith(ns) else ""
            return ":" + local if local and re.fullmatch(r"[A-Za-z_][\w\-]*", local) else f"<{iri}>"
        kinds_of = {t["iri"]: kind for t, kind, _, _, _ in chosen}

        def class_of(term_iri) -> str | None:
            """The address of the class made from a term: one written now, or one that is there already."""
            term_iri = str(term_iri or "")
            if term_iri in address and (kinds_of.get(term_iri) or made["linked"].get(term_iri, {}).get("kind")) == "class":
                return address[term_iri]
            return None
        for t, kind, iri, renamed, it in chosen:
            lines = [f"{name(iri)} a owl:{KINDS[kind].split('#')[-1]}", f"rdfs:label {_lit(t['label'])}"]
            if t["definition"].strip():
                lines.append(f"skos:definition {_lit(t['definition'].strip())}")
            lines += [f"skos:altLabel {_lit(a)}" for a in t["alt"]]
            parent = up.get(t["iri"])
            if parent and parent in address and kind == "class" and (kinds_of.get(parent) or made["linked"].get(parent, {}).get("kind")) == "class":
                lines.append(f"rdfs:subClassOf {name(address[parent])}")
            of, to = class_of(it.get("of")), class_of(it.get("to"))
            if kind in ("object", "data") and of:
                lines.append(f"rdfs:domain {name(of)}")
            if kind == "object" and to:
                lines.append(f"rdfs:range {name(to)}")
            if kind == "data" and it.get("valueType") in TYPES:
                lines.append(f"rdfs:range xsd:{TYPES[it['valueType']]}")
            if kind == "individual" and of:
                lines.append(f"a {name(of)}")
            lines.append(f"prov:wasDerivedFrom <{t['iri']}>")
            blocks.append(" ;\n    ".join(lines) + " .")
            added.append({"label": t["label"], "kind": kind, "iri": iri, "renamed": renamed})
        if not blocks:
            return {"file": path.name, "id": None, "added": [], "skipped": skipped, "new": False}
        if new:
            onto = ns.rstrip("#/")
            head = [f"@prefix : <{ns}> ."] + [f"@prefix {p}: <{b}> ." for p, b in _PREFIXES.items()]
            out = "\n".join(head) + f"\n\n<{onto}> a owl:Ontology ;\n    rdfs:label {_lit('Ontology from the vocabulary')} .\n\n" + "\n\n".join(blocks) + "\n"
        else:
            missing = [f"@prefix {p}: <{b}> ." for p, b in _PREFIXES.items() if not re.search(rf"@prefix\s+{p}:\s|PREFIX\s+{p}:\s", text)]
            if not re.search(r"@prefix\s+:\s|PREFIX\s+:\s", text) and any(b.startswith(":") for b in blocks):
                missing.insert(0, f"@prefix : <{ns}> .")
            out = text.rstrip("\n") + f"\n\n# Added from the vocabulary on {now_iso()[:10]}\n" + ("\n".join(missing) + "\n\n" if missing else "\n") + "\n\n".join(blocks) + "\n"
        try:
            Graph().parse(data=out, format="turtle")      # what is written must read back; otherwise nothing is written
        except Exception as err:
            raise ApiError(500, "write_failed", f"The result would not be valid Turtle, so nothing was written: {str(err).splitlines()[0][:200]}") from err
        wsmod.atomic_write(path, out.encode("utf-8"))
        infos = store.WORKSPACE.files(max_age=0).values()
        fid = next((i.id for i in infos if i.path == path), None)
        return {"file": path.name, "id": fid, "added": added, "skipped": skipped, "new": new, "namespace": ns}

