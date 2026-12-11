"""Competency questions put to an ontology file: can its classes and relations answer them?

Every ontology file of the workspace has its own questions and its own last check, kept in `.ontodesk/questions.json`. A question that asks several
things is split into simple parts (once per set of questions), and the model says for every part whether the ontology
can answer it and by which path, or what is missing. Nothing is run against data: this is about the model alone.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path

from rdflib import OWL, RDF, RDFS, Graph, URIRef
from rdflib.namespace import SKOS

from ontodesk.core import assistant, draft, store, vocab
from ontodesk.core.store import ApiError, now_iso
from ontodesk.versions import workspace as wsmod

MOST_CLASSES = 600             # classes named to the model
MOST_LINKS = 300               # relations and attributes named to the model
PARTS_PER_ASK = 30
_lock = threading.Lock()


def _path() -> Path:
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "Questions need a workspace.")
    return Path(store.WORKSPACE.root) / wsmod.VERSIONS_DIR / "questions.json"


def _load() -> dict:
    """{"byFile": {file name: {"questions", "parts", "partsFor", "result"}}, "unfiled": [questions of no file]}."""
    try:
        got = json.loads(_path().read_text(encoding="utf-8"))
        got = got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        got = {}
    if "byFile" in got:
        got.setdefault("unfiled", [])
        return got
    # the shape of before: one list for the whole workspace, checked against a set of files
    asked = [q for q in got.get("questions") or [] if isinstance(q, str)]
    res = got.get("result") if isinstance(got.get("result"), dict) else None
    names = [n for n in ((res or {}).get("files") or got.get("files") or []) if isinstance(n, str)]
    out: dict = {"byFile": {}, "unfiled": [] if names else asked}
    for n in names:
        out["byFile"][n] = {"questions": list(asked)}
        if res and len(names) == 1:                   # a check of several files together says nothing of one of them
            out["byFile"][n].update({"result": res, "parts": got.get("parts"), "partsFor": got.get("partsFor")})
    return out


def _save(st: dict) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(p, json.dumps(st, ensure_ascii=False).encode("utf-8"))


def _files() -> dict:
    """The ontology files of the workspace by name; the vocabulary is no ontology."""
    mine = set(vocab.files())
    return {i.name: i for i in store.WORKSPACE.files(max_age=0).values() if i.name not in mine}


def _entry(e: dict) -> dict:
    asked = e.get("questions") or []
    res = e.get("result")
    if res and res.get("questions") != asked:
        res = {**res, "stale": True}                  # the questions were changed since the check
    return {"questions": asked, "result": res}


def state() -> dict:
    """Per ontology file its questions and last check; the files there are; questions that wait for a file."""
    st = _load()
    there = _files()
    try:
        from_draft = draft.result().get("questions") or []
    except Exception:                                 # noqa: BLE001
        from_draft = []
    return {"available": sorted(there, key=str.lower),
            "files": {n: _entry(e) for n, e in st["byFile"].items() if n in there},
            "unfiled": st.get("unfiled") or [], "draftQuestions": from_draft}


def _known(file) -> str:
    if not isinstance(file, str) or file not in _files():
        raise ApiError(404, "not_found", "That ontology file is not in this workspace.")
    return file


def save(file, questions) -> dict:
    """Set the questions of one file."""
    file = _known(file)
    with _lock:
        st = _load()
        st["byFile"].setdefault(file, {})["questions"] = draft.clean_questions(questions if questions is not None else [])
        _save(st)
    return state()


def _name(g: Graph, s) -> str:
    for p in (RDFS.label, SKOS.prefLabel):
        for o in g.objects(s, p):
            if str(o).strip():
                return " ".join(str(o).split())[:80]
    text = str(s)
    return text.rsplit("#", 1)[-1].rsplit("/", 1)[-1][:80] or text[:80]


def outline(names: list[str]) -> dict:
    """What the chosen files say an ontology has: the classes as a tree, the relations between them, the attributes."""
    there = _files()
    g = Graph()
    for n in names:
        try:
            g.parse(data=Path(there[n].path).read_text(encoding="utf-8"), format="turtle")
        except Exception as err:                      # noqa: BLE001
            raise ApiError(422, "bad_file", f"{n} could not be read as Turtle: {str(err).splitlines()[0][:160]}") from err
    classes = {s for t in (OWL.Class, RDFS.Class) for s in g.subjects(RDF.type, t) if isinstance(s, URIRef)}
    up: dict = {}
    for c in classes:
        for o in g.objects(c, RDFS.subClassOf):
            if isinstance(o, URIRef) and o in classes and o != c:
                up[c] = o
                break
    kids: dict = {}
    for c, o in up.items():
        kids.setdefault(o, []).append(c)
    lines: list[str] = []

    def walk(c, depth, seen):
        if len(lines) >= MOST_CLASSES or c in seen:
            return
        lines.append("  " * depth + "- " + _name(g, c))
        for k in sorted(kids.get(c, []), key=lambda x: _name(g, x).lower()):
            walk(k, depth + 1, seen | {c})
    for c in sorted((c for c in classes if c not in up), key=lambda x: _name(g, x).lower()):
        walk(c, 0, frozenset())

    def ends(p, which):
        got = [_name(g, o) for o in g.objects(p, which) if isinstance(o, URIRef)]
        return " or ".join(got[:3]) if got else "(any)"
    relations = sorted({f"- {ends(p, RDFS.domain)} --{_name(g, p)}--> {ends(p, RDFS.range)}" for p in g.subjects(RDF.type, OWL.ObjectProperty) if isinstance(p, URIRef)})[:MOST_LINKS]
    attributes = sorted({f"- {ends(p, RDFS.domain)} . {_name(g, p)}" for p in g.subjects(RDF.type, OWL.DatatypeProperty) if isinstance(p, URIRef)})[:MOST_LINKS]
    return {"classes": len(classes), "relations": len(relations), "attributes": len(attributes),
            "text": "Classes (a class under another is a sort of it):\n" + ("\n".join(lines) or "(none)") + "\n\nRelations between classes:\n" + ("\n".join(relations) or "(none)")
                    + "\n\nAttributes (a value a thing of the class has):\n" + ("\n".join(attributes) or "(none)")}


def _question(text: str, parts: list[str]) -> str:
    return ("An ontology has this:\n\n" + text + "\n\n"
            "Questions it should be able to answer:\n" + "\n".join(f"Q{i + 1}. {q}" for i, q in enumerate(parts)) + "\n\n"
            "For each question say whether data described with this ontology could answer it. It can when there is a class for what the question asks about, "
            "and either a relation that connects it to a class for what it asks by, or an attribute that holds the value asked for. A relation or attribute of a class holds for the classes under it too. "
            "Judge by what is written above only; do not assume anything that is not there. "
            "Give \"covered\" (true or false), \"how\": the relations and attributes that answer it, written as above (Class --relation--> Class, or Class . attribute), several separated by \"; \", "
            "and for a question that is not covered \"missing\": what is lacking, in a few words (for example: no class for supplier; no relation from Defect to Machine).\n"
            'Answer as {"questions": [{"n": 1, "covered": true, "how": "Defect --has cause--> Cause", "missing": ""}]}, one entry for every question.')


def _ask(user: str, max_tokens: int) -> dict | None:
    for attempt in range(3):
        try:
            got = assistant.chat(draft._SYSTEM, user, max_tokens=max_tokens)
            return got if isinstance(got, dict) else None
        except ApiError as err:
            if err.code not in ("llm_busy", "llm_answer", "llm_down") or attempt == 2:
                if err.code == "llm_answer":
                    return None
                raise
            time.sleep(2 * (attempt + 1))
    return None


def check(file) -> dict:
    """Put the questions of a file to that file. One request splits the questions (kept until they change), then one
    per thirty parts asks what the ontology can answer."""
    s_ = assistant.settings()
    if s_["mode"] == "off" or not s_.get("model"):
        raise ApiError(409, "llm_off", "Checking questions needs the assistant. Switch it on under Assistant and choose a model.")
    file = _known(file)
    kept = _load()["byFile"].get(file) or {}
    questions = kept.get("questions") or []
    if not questions:
        raise ApiError(422, "bad_request", "Give at least one question.")
    onto = outline([file])
    if not onto["classes"]:
        raise ApiError(422, "empty", f"{file} holds no classes.")
    sig = hashlib.sha256("\n".join(questions).encode("utf-8")).hexdigest()
    parts = kept.get("parts") if kept.get("partsFor") == sig and len(kept.get("parts") or []) == len(questions) else None
    if parts is None:
        parts = draft._take_parts(questions, _ask(draft._parts_question(questions), 60 * draft.MOST_PARTS * len(questions) + 400))
    flat = [p for ps in parts for p in ps]
    said: list[dict] = []
    for at in range(0, len(flat), PARTS_PER_ASK):
        got = _ask(_question(onto["text"], flat[at:at + PARTS_PER_ASK]), 60 * len(flat[at:at + PARTS_PER_ASK]) + 400)
        for r in (got or {}).get("questions") or []:
            if isinstance(r, dict) and isinstance(r.get("n"), int):
                said.append({**r, "n": r["n"] + at})
    coverage = draft._covered(questions, parts, {"questions": said})
    with _lock:
        now = _load()
        now["byFile"].setdefault(file, {"questions": questions}).update({
            "parts": parts, "partsFor": sig,
            "result": {"at": now_iso(), "files": [file], "questions": questions, "coverage": coverage, "model": assistant.settings().get("model") or "",
                       "classes": onto["classes"], "relations": onto["relations"], "attributes": onto["attributes"]}})
        _save(now)
    return state()


# ---------------------------------------------------------------- closing gaps: what to add so that an open part can be answered

MOST_GAPS = 30                 # open parts put to the model in one go
_TYPE_WORDS = {"text": "string", "number": "decimal", "whole number": "integer", "date": "date", "date and time": "dateTime", "yes/no": "boolean"}


def _open_parts(entry: dict) -> list[dict]:
    """The parts of the questions the last check found no answer for, each with what was said to be missing."""
    out = []
    for c in ((entry.get("result") or {}).get("coverage") or []):
        for p in (c.get("parts") or [{"text": c["question"], "covered": c.get("covered"), "missing": c.get("missing")}]):
            if p.get("covered") is False and str(p.get("text") or "").strip():
                out.append({"text": str(p["text"]).strip(), "missing": str(p.get("missing") or "")})
    return out


def _classes(file: str) -> tuple[Graph, dict]:
    """The file as a graph, and its classes by name (label, and the name in the address), for looking one up."""
    there = _files()
    g = Graph()
    try:
        g.parse(data=Path(there[file].path).read_text(encoding="utf-8-sig"), format="turtle")
    except Exception as err:                          # noqa: BLE001
        raise ApiError(422, "bad_file", f"{file} could not be read as Turtle: {str(err).splitlines()[0][:160]}") from err
    by: dict = {}
    for t in (OWL.Class, RDFS.Class):
        for c in g.subjects(RDF.type, t):
            if isinstance(c, URIRef):
                local = str(c).rsplit("#", 1)[-1].rsplit("/", 1)[-1]
                for name in (_name(g, c), local):
                    by.setdefault(draft._key(name), c)
    return g, by


def _gaps_question(text: str, parts: list[dict]) -> str:
    return ("An ontology has this:\n\n" + text + "\n\n"
            "It cannot answer these questions yet:\n" + "\n".join(f"G{i + 1}. {p['text']}" + (f"  (said to be missing: {p['missing']})" if p["missing"] else "") for i, p in enumerate(parts)) + "\n\n"
            "Propose the least that has to be added so that each can be answered: a class for a kind of thing that has none, a relation between two classes, "
            "or an attribute (a value a thing of a class has: a date, a number, a text). Use the classes that are there wherever one fits; name a new class only when none does. "
            "\"from\", \"to\", \"of\" and \"under\" must each be a class named above or one you propose here; \"under\" is the class a new class is a sort of, or empty. "
            "Short names in the language and style of the ontology. \"type\" is one of: text, number, whole number, date, date and time, yes/no. "
            "\"gap\" is the number of the question it is for. Propose nothing for a question that asks for a judgement or for what is absent.\n"
            'Answer as {"classes": [{"name": "Supplier", "about": "A company that delivers material.", "under": "", "gap": 1}], '
            '"relations": [{"name": "delivered by", "from": "Material", "to": "Supplier", "meaning": "Who delivered a material.", "gap": 1}], '
            '"attributes": [{"name": "delivery date", "of": "Material", "type": "date", "meaning": "When a material was delivered.", "gap": 2}]}')


def gaps(file, parts: list[str] | None = None) -> dict:
    """What the model proposes to add to the file so that open parts of its questions can be answered: classes,
    relations and attributes, each for one part. `parts`: only these parts; none: all that are open. Nothing is
    written; `add` does that for what the person keeps."""
    s_ = assistant.settings()
    if s_["mode"] == "off" or not s_.get("model"):
        raise ApiError(409, "llm_off", "This needs the assistant. Switch it on under Assistant and choose a model.")
    file = _known(file)
    waiting = _open_parts(_load()["byFile"].get(file) or {})
    if parts:
        waiting = [p for p in waiting if p["text"] in set(parts)]
    waiting = waiting[:MOST_GAPS]
    if not waiting:
        raise ApiError(422, "bad_request", "No part of a question is open. Check the questions first.")
    onto = outline([file])
    _, by = _classes(file)
    got = _ask(_gaps_question(onto["text"], waiting), 160 * len(waiting) + 600) or {}
    word = lambda v, n=80: " ".join(str(v or "").split())[:n]      # noqa: E731
    part_of = lambda r: waiting[r["gap"] - 1]["text"] if isinstance(r.get("gap"), int) and 1 <= r["gap"] <= len(waiting) else ""      # noqa: E731
    classes, seen = [], set()
    for r in got.get("classes") or []:
        if not isinstance(r, dict):
            continue
        name = word(r.get("name"))
        if name and draft._key(name) not in by and draft._key(name) not in seen:      # a class that is there needs no proposing
            seen.add(draft._key(name))
            classes.append({"name": name, "about": word(r.get("about"), 300), "under": word(r.get("under")), "for": part_of(r)})
    ok = lambda n: bool(n) and (draft._key(n) in by or draft._key(n) in seen)      # noqa: E731  (a class of the file, or one proposed here)
    relations, attributes, taken = [], [], set()
    for r in got.get("relations") or []:
        if isinstance(r, dict) and word(r.get("name")) and ok(word(r.get("from"))) and ok(word(r.get("to"))) and draft._key(word(r.get("name"))) not in taken:
            taken.add(draft._key(word(r.get("name"))))
            relations.append({"name": word(r.get("name")), "from": word(r.get("from")), "to": word(r.get("to")), "meaning": word(r.get("meaning"), 300), "for": part_of(r)})
    for r in got.get("attributes") or []:
        if isinstance(r, dict) and word(r.get("name")) and ok(word(r.get("of"))) and draft._key(word(r.get("name"))) not in taken:
            taken.add(draft._key(word(r.get("name"))))
            kind = word(r.get("type")).lower()
            attributes.append({"name": word(r.get("name")), "of": word(r.get("of")), "type": kind if kind in _TYPE_WORDS else "text", "meaning": word(r.get("meaning"), 300), "for": part_of(r)})
    for c in classes:
        if not ok(c["under"]) or draft._key(c["under"]) == draft._key(c["name"]):
            c["under"] = ""
    return {"file": file, "parts": [p["text"] for p in waiting], "classes": classes, "relations": relations, "attributes": attributes}


def add(file, classes: list[dict] | None, relations: list[dict] | None, attributes: list[dict] | None) -> dict:
    """Write the proposals the person kept into the ontology file: classes, relations as object properties,
    attributes as datatype properties, each with a note saying which question it was proposed for. The file is added
    to at its end; what is there stays as it is."""
    from rdflib import Literal

    from ontodesk.core import promote
    file = _known(file)
    info = next((f for f in promote._ontology_files() if f["name"] == file), None)
    if info is None:
        raise ApiError(404, "not_found", "That ontology file is not in this workspace.")
    path, text, ns, _ = promote._target({"file": info["id"]})          # says so when the file is read-only or has unsaved changes
    g, by = _classes(file)
    have = {str(x) for x in g.subjects() if isinstance(x, URIRef)}
    lit = lambda t: Literal(t, lang="en").n3()                         # noqa: E731
    name_of = lambda iri: ":" + iri[len(ns):] if iri.startswith(ns) and re.fullmatch(r"[A-Za-z_][\w\-]*", iri[len(ns):]) else f"<{iri}>"      # noqa: E731
    word = lambda v, n=80: " ".join(str(v or "").split())[:n]          # noqa: E731
    blocks, added, skipped = [], [], []
    new_class: dict = {}

    def address(label: str, kind: str) -> str | None:
        iri = ns + promote._local(label, kind)
        if iri in have:
            return None
        have.add(iri)
        return iri

    def note(row: dict) -> list[str]:
        return [f"skos:editorialNote {lit('Proposed to answer: ' + word(row.get('for'), 300))}"] if word(row.get("for")) else []

    rows = [r for r in classes or [] if isinstance(r, dict) and word(r.get("name"))]
    for r in rows:                                    # the addresses first: a new class may stand under another new one
        if draft._key(word(r["name"])) in by:
            skipped.append(word(r["name"]))
            continue
        iri = address(word(r["name"]), "class")
        if iri is None:
            skipped.append(word(r["name"]))
            continue
        new_class[draft._key(word(r["name"]))] = iri
    cls = lambda n: str(by[draft._key(n)]) if draft._key(n) in by else new_class.get(draft._key(n))      # noqa: E731
    for r in rows:
        iri = new_class.get(draft._key(word(r["name"])))
        if not iri:
            continue
        lines = [f"{name_of(iri)} a owl:Class", f"rdfs:label {lit(word(r['name']))}"]
        if word(r.get("about"), 300):
            lines.append(f"skos:definition {lit(word(r['about'], 300))}")
        up = cls(word(r.get("under"))) if word(r.get("under")) else None
        if up and up != iri:
            lines.append(f"rdfs:subClassOf {name_of(up)}")
        blocks.append(" ;\n    ".join(lines + note(r)) + " .")
        added.append({"name": word(r["name"]), "kind": "class"})
    for r in relations or []:
        if not isinstance(r, dict) or not word(r.get("name")):
            continue
        a, b = cls(word(r.get("from"))), cls(word(r.get("to")))
        iri = address(word(r["name"]), "object") if a and b else None
        if iri is None:
            skipped.append(word(r["name"]))
            continue
        lines = [f"{name_of(iri)} a owl:ObjectProperty", f"rdfs:label {lit(word(r['name']))}", f"rdfs:domain {name_of(a)}", f"rdfs:range {name_of(b)}"]
        if word(r.get("meaning"), 300):
            lines.append(f"skos:definition {lit(word(r['meaning'], 300))}")
        blocks.append(" ;\n    ".join(lines + note(r)) + " .")
        added.append({"name": word(r["name"]), "kind": "relation"})
    for r in attributes or []:
        if not isinstance(r, dict) or not word(r.get("name")):
            continue
        a = cls(word(r.get("of")))
        iri = address(word(r["name"]), "data") if a else None
        if iri is None:
            skipped.append(word(r["name"]))
            continue
        lines = [f"{name_of(iri)} a owl:DatatypeProperty", f"rdfs:label {lit(word(r['name']))}", f"rdfs:domain {name_of(a)}",
                 f"rdfs:range xsd:{_TYPE_WORDS.get(word(r.get('type')).lower(), 'string')}"]
        if word(r.get("meaning"), 300):
            lines.append(f"skos:definition {lit(word(r['meaning'], 300))}")
        blocks.append(" ;\n    ".join(lines + note(r)) + " .")
        added.append({"name": word(r["name"]), "kind": "attribute"})
    if not blocks:
        return {"file": file, "added": [], "skipped": skipped}
    missing = [f"@prefix {p}: <{b}> ." for p, b in promote._PREFIXES.items() if p in ("owl", "rdfs", "skos", "xsd") and not re.search(rf"@prefix\s+{p}:\s|PREFIX\s+{p}:\s", text)]
    if not re.search(r"@prefix\s+:\s|PREFIX\s+:\s", text) and any(b.startswith(":") or " :" in b for b in blocks):
        missing.insert(0, f"@prefix : <{ns}> .")
    out = text.rstrip("\n") + f"\n\n# Proposed for competency questions and added on {now_iso()[:10]}\n" + ("\n".join(missing) + "\n\n" if missing else "\n") + "\n\n".join(blocks) + "\n"
    try:
        Graph().parse(data=out, format="turtle")      # what is written must read back; otherwise nothing is written
    except Exception as err:                          # noqa: BLE001
        raise ApiError(500, "write_failed", f"The result would not be valid Turtle, so nothing was written: {str(err).splitlines()[0][:200]}") from err
    wsmod.atomic_write(path, out.encode("utf-8"))
    store.WORKSPACE.files(max_age=0)
    return {"file": file, "added": added, "skipped": skipped}


# ---------------------------------------------------------------- files: a sample to fill in, and the questions with their result

SAMPLE = ["Which cause leads to a spine break?", "Which check measures the strength of a binding, and which machine is it done on?"]
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


HEAD = ["No.", "Question", "Part of the question", "Answered", "How it is answered", "What is missing"]


_WORD = {True: "yes", False: "no", "unchecked": "not checked"}


def _rows(coverage: list) -> list[list]:
    """Every question with where it stands, in a line how it is answered and what is missing, and under it one row
    per part."""
    word = lambda v: _WORD.get(v, "no answer")      # noqa: E731
    rows = []
    for n, c in enumerate(coverage, 1):
        if not isinstance(c, dict) or not str(c.get("question") or "").strip():
            continue
        parts = [p for p in c.get("parts") or [] if isinstance(p, dict)]
        done = sum(1 for p in parts if p.get("covered") is True)
        stand = word(c.get("covered"))
        if parts and c.get("covered") is False:
            stand = f"{done} of {len(parts)} parts"
        rows.append([n, str(c["question"]), "", stand, str(c.get("how") or ""), str(c.get("missing") or "")])
        for p in parts:
            rows.append(["", "", str(p.get("text") or ""), word(p.get("covered")), str(p.get("how") or "") if p.get("covered") is True else "", str(p.get("missing") or "") if p.get("covered") is False else ""])
    return rows


def _sheets(coverage: list | None, files: list | None) -> list[tuple[str, list[list]]]:
    """What goes out, one sheet per file: a result from elsewhere (a draft) as it is, else the questions of the named
    files (of every file that has questions when none is named) with their last check."""
    if coverage is not None:
        return [("", _rows(coverage))]
    st = state()["files"]
    names = [n for n in files if n in st] if files else [n for n in st if st[n]["questions"]]
    out = []
    for n in names:
        by_q = {c["question"]: c for c in (st[n]["result"] or {}).get("coverage") or []}
        out.append((n, _rows([by_q.get(q) or {"question": q, "covered": "unchecked"} for q in st[n]["questions"]])))
    return out or [("", [])]


def build(kind: str, what: str, coverage: list | None = None, files: list | None = None) -> tuple[str, bytes, str]:
    """A file to download: `what` is "sample" (a sheet to fill in) or "questions" (the questions with the last check,
    one sheet per ontology file; in CSV, a first column that names the file when there are several)."""
    if what not in ("sample", "questions") or kind not in ("xlsx", "csv"):
        raise ApiError(422, "bad_request", "Unknown kind of file.")
    sample = what == "sample"
    sheets = [("", [[q] for q in SAMPLE])] if sample else _sheets(coverage, files)
    head = ["Question"] if sample else HEAD
    name = "competency-questions-sample" if sample else "competency-questions"
    if kind == "csv":
        import csv
        import io
        out = io.StringIO()
        w = csv.writer(out)
        many = len(sheets) > 1
        w.writerow((["File"] if many else []) + head)
        for title, rows in sheets:
            w.writerows(([title] if many else []) + r for r in rows)
        return name + ".csv", ("\ufeff" + out.getvalue()).encode("utf-8"), "text/csv; charset=utf-8"
    import io
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError:
        raise ApiError(501, "no_excel", "This installation cannot write Excel files. Choose CSV.") from None
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    used: set = set()
    for title, rows in sheets:
        base = "".join(ch for ch in (title if len(sheets) > 1 else "Questions") if ch not in "[]:*?/\\")[:28] or "Questions"
        tab, n = base, 1
        while tab.lower() in used:                    # two files whose names are alike once shortened
            n += 1
            tab = f"{base[:25]} {n}"
        used.add(tab.lower())
        ws = wb.create_sheet(tab)
        ws.append(head)
        for r in rows:
            ws.append(r)
        for c in ws[1]:
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="E4EDFC")
        for i, width in enumerate(([90] if sample else [6, 70, 55, 16, 60, 50])[:len(head)]):
            ws.column_dimensions["ABCDEF"[i]].width = width
        if not sample:
            for row in ws.iter_rows(min_row=2):
                if row[1].value:                      # the row of a question stands out from the rows of its parts
                    row[1].font = Font(bold=True)
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A2"
    if sample:
        info = wb.create_sheet("How to fill in")
        for line in ("One question per row in column A of the sheet \"Questions\", under the heading \"Question\".",
                     "Replace the two example rows with your own questions.",
                     "A question may ask several things; the app splits it into simple parts.",
                     "Other columns and other sheets are ignored."):
            info.append([line])
        info.column_dimensions["A"].width = 100
    out = io.BytesIO()
    wb.save(out)
    return name + ".xlsx", out.getvalue(), _XLSX


def save_to(folder: str, kind: str, what: str, replace: bool = False, coverage: list | None = None, files: list | None = None) -> dict:
    """Write the sample or the questions into a folder the user chose."""
    try:
        here = Path(folder).expanduser()
        if not folder.strip() or not here.is_absolute():
            raise ValueError
        here = here.resolve()
    except (OSError, ValueError, RuntimeError):
        raise ApiError(400, "bad_path", "Choose a folder first.") from None
    if not here.is_dir():
        raise ApiError(404, "not_found", f"{here} is not a folder.")
    name, content, _ = build(kind, what, coverage, files)
    path = here / name
    if path.exists() and not replace:
        raise ApiError(409, "exists", f"{name} is already in that folder.")
    try:
        wsmod.atomic_write(path, content)
    except OSError as err:
        raise ApiError(500, "write_failed", f"Could not write {name}: {err.strerror or err}") from err
    return {"name": name, "path": str(path)}


def adopt(asked: list[str], file: str | None) -> None:
    """Take over the questions a draft was made for: they become the questions of the file written from it (or wait
    for a file, when none was written)."""
    asked = draft.clean_questions(asked or [])
    if not asked:
        return
    with _lock:
        st = _load()
        have = st["byFile"].setdefault(file, {}).setdefault("questions", []) if file else st.setdefault("unfiled", [])
        have.extend(q for q in asked if q not in have)
        _save(st)


def take_unfiled(file) -> dict:
    """Give the questions that wait for a file to this one."""
    file = _known(file)
    with _lock:
        st = _load()
        have = st["byFile"].setdefault(file, {}).setdefault("questions", [])
        have.extend(q for q in st.get("unfiled") or [] if q not in have)
        st["unfiled"] = []
        _save(st)
    return state()
