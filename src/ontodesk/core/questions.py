"""Competency questions put to an ontology file: can its classes and relations answer them?

Every ontology file of the workspace has its own questions and its own last check, kept in `.ontodesk/questions.json`. A question that asks several
things is split into simple parts (once per set of questions), and the model says for every part whether the ontology
can answer it and by which path, or what is missing. Nothing is run against data: this is about the model alone.
"""

from __future__ import annotations

import hashlib
import json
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
    return {i.name: i for i in store.WORKSPACE.files(max_age=0).values() if i.name != vocab.FILE}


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
