"""A first ontology, drafted from documents: a base for a person to build on.

Files are read for candidate phrases as elsewhere in the app. A language model then does what rules cannot: it says
what the field is about (a handful of kinds of thing), which candidates are concepts of the field and which are only
wording, what each concept means, which concept is a kind of which, and how the kinds relate. Every item keeps the
sentence it rests on. Nothing is written until a person has looked at the draft and confirmed it; what is written is
an ordinary ontology file, and, if wanted, the same concepts as terms of the vocabulary with their tree.

Quality goes before coverage: a phrase with no meaning that can be stated is no concept and is left out."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from rdflib import Graph, Literal

from ontodesk.core import assist_terms, assistant, promote, readings, store, vocab
from ontodesk.core.store import ApiError, now_iso
from ontodesk.versions import workspace as wsmod

MOST_CANDIDATES = 500          # phrases put to the model for one draft
PER_ASK = 25                   # phrases per question
MOST_KINDS = 10
MOST_RELATIONS = 12
MOST_ASKED_KINDS = 8           # kinds that only the questions call for, on top of those of the documents
MOST_ASKED_RELATIONS = 24      # relations that only the questions call for
MOST_ASKED_ATTRIBUTES = 24     # attributes (a date, a value, a status) that the questions call for
MOST_PARTS = 6                 # simple parts one question is split into
ASK_AT_ONCE = 4
_lock = threading.Lock()
_job: dict = {"thread": None, "stop": False, "root": None}
_SYSTEM = ("You help draft the first version of an ontology from the documents of an organisation. You use only what the documents say. "
           "You answer with one JSON object and nothing else.")
_NOT_A_KIND = re.compile(r"^(?:other|others|misc|miscellaneous|concept|concepts|term|terms|thing|things|general|various|sonstige[s]?|begriff[e]?)$", re.I)


def _dir(root: Path | None = None) -> Path:
    root = root or store.WORKSPACE.root
    if root is None:
        raise ApiError(400, "no_workspace", "Drafting an ontology needs a workspace.")
    return Path(root) / ".ontodesk" / "draft"


def _load(root: Path | None = None) -> dict:
    try:
        st = json.loads((_dir(root) / "state.json").read_text(encoding="utf-8"))
        return st if isinstance(st, dict) else {"status": "none", "files": []}
    except (OSError, ValueError):
        return {"status": "none", "files": []}


def _save(st: dict, root: Path | None = None) -> None:
    d = _dir(root)
    d.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(d / "state.json", json.dumps(st, ensure_ascii=False).encode("utf-8"))


def _update(root: Path, **changes) -> dict:
    with _lock:
        st = _load(root)
        st.update(changes)
        _save(st, root)
        return st


def _running(root: Path | None = None) -> bool:
    t = _job["thread"]
    return bool(t and t.is_alive() and _job["root"] == str(root or store.WORKSPACE.root))


def state() -> dict:
    if store.WORKSPACE.root is None:
        return {"status": "none", "files": [], "running": False}
    st = _load()
    live = _running()
    if not live and st.get("status") == "running":
        st["status"] = "interrupted"                  # the app was closed while it worked
        _save(st)
    try:
        ready = json.loads((_dir() / "result.json").read_text(encoding="utf-8"))
        st["concepts"] = len(ready.get("concepts") or [])
    except (OSError, ValueError):
        st["concepts"] = 0
    return {**st, "running": live}


MOST_QUESTIONS = 60


def clean_questions(raw) -> list[str]:
    """Competency questions as a list: one per line or entry, without numbering, each once."""
    rows = raw.splitlines() if isinstance(raw, str) else list(raw or [])
    out, seen = [], set()
    for r in rows:
        q = re.sub(r"^\s*(?:(?:CQ|Q)?\s*\d{1,3}\s*[.):\-]\s*|[-*•]\s+)", "", " ".join(str(r or "").split()), flags=re.I).strip()
        if len(q) >= 8 and q.lower() not in seen:
            seen.add(q.lower())
            out.append(q[:300])
    return out[:MOST_QUESTIONS]


def questions_from_file(name: str, data: bytes) -> list[str]:
    """The competency questions in a sheet or a text file: the column whose heading says so, else the column that
    holds the most questions, one per row."""
    low = name.lower()
    rows: list[list[str]] = []
    try:
        if low.endswith((".xlsx", ".xlsm")):
            import io

            from openpyxl import load_workbook
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            for sheet in book.worksheets:
                for row in sheet.iter_rows(values_only=True):
                    rows.append(["" if c is None else str(c).strip() for c in row])
                if any(any(r) for r in rows):
                    break
        elif low.endswith((".csv", ".tsv")):
            import csv
            import io
            text = data.decode("utf-8-sig", "replace")
            rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter="\t" if low.endswith(".tsv") or text.count("\t") > text.count(",") else ";" if text.count(";") > text.count(",") else ",")]
        else:
            return clean_questions(data.decode("utf-8-sig", "replace"))
    except Exception as err:                         # noqa: BLE001
        raise ApiError(422, "bad_file", f"{name} cannot be read: {str(err).splitlines()[0][:160]}") from err
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    width = max(len(r) for r in rows)
    cols = [[r[i] if i < len(r) else "" for r in rows] for i in range(width)]
    named = next((i for i, c in enumerate(cols) if re.search(r"question|frage|\bcq\b", c[0], re.I)), None)
    if named is not None:
        return clean_questions(cols[named][1:])
    best = max(range(width), key=lambda i: (sum(c.rstrip().endswith("?") for c in cols[i]), sum(len(c) for c in cols[i])))
    col = cols[best]
    return clean_questions(col[1:] if col and not col[0].rstrip().endswith("?") and len(col[0].split()) <= 4 else col)


def start(files: list[tuple], field: str, left: list[dict] | None = None, questions=None) -> dict:
    """Begin a draft from these files: (name, content or a way to get it). `field`: what the ontology is about, in the
    person's words. `questions`: what the ontology should be able to answer (competency questions), if there are any."""
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "Drafting an ontology needs a workspace.")
    root = Path(store.WORKSPACE.root)
    s = assistant.settings()
    if s["mode"] == "off" or not s["model"]:
        raise ApiError(409, "llm_off", "Drafting an ontology needs the assistant: it is the model that tells a concept from mere wording. Switch it on under Assistant and choose a model.")
    field = " ".join((field or "").split())[:1200]      # may be empty: then the model says what the documents are about
    if _running(root):
        raise ApiError(409, "busy", "A draft is being made. Wait for it, or stop it first.")
    bad = [name for name, _ in files if not name.lower().endswith(readings.KINDS)]
    if bad:
        raise ApiError(415, "bad_file", f"{bad[0]} cannot be read this way. Read are PDF, Word, PowerPoint, Excel, CSV, HTML and text, also in a zip.")
    if len(files) > readings.MAX_FILES:
        raise ApiError(413, "too_many", f"That makes {len(files):,} files. At most {readings.MAX_FILES} are read for one draft.")
    with _lock:
        d = _dir(root)
        shutil.rmtree(d / "in", ignore_errors=True)
        (d / "result.json").unlink(missing_ok=True)
        (d / "in").mkdir(parents=True, exist_ok=True)
        listed, have = [], set()
        for n, (name, data) in enumerate(files):
            if callable(data):
                data = data()
            sha = hashlib.sha256(data).hexdigest()
            if sha in have or not data.strip():
                continue
            have.add(sha)
            fid = f"{n:04d}"
            (d / "in" / fid).write_bytes(data)
            shown = name.replace("\\", "/").strip("/")
            listed.append({"id": fid, "name": shown if len(shown) <= 160 else "…" + shown[-159:], "sha": sha, "state": "waiting", "error": None})
        if not listed:
            raise ApiError(422, "empty", "Those files hold nothing to read.")
        _save({"status": "running", "step": "reading", "percent": 0, "doing": "Reading the files", "field": field, "questions_asked": clean_questions(questions), "files": listed, "leftOutFiles": list(left or [])[:400],
               "model": s["model"], "outside": s["mode"] in assistant.EXTERNAL, "started": now_iso(), "finished": None, "error": None, "trouble": None, "weak": [],
               "questions": 0, "questionsDone": 0, "waitingSince": None}, root)
        _job.update({"stop": False, "root": str(root)})
        t = threading.Thread(target=_run, args=(root,), daemon=True, name="ontodesk-draft")
        _job["thread"] = t
        t.start()
    return state()


def stop() -> dict:
    _job["stop"] = True
    return state()


def discard() -> dict:
    root = Path(store.WORKSPACE.root)
    _job["stop"] = True
    t = _job["thread"]
    if t and t.is_alive() and _job["root"] == str(root):
        t.join(20)
    shutil.rmtree(_dir(root), ignore_errors=True)
    return state()


def wait(timeout: float = 300) -> None:
    t = _job["thread"]
    if t:
        t.join(timeout)


# ---------------------------------------------------------------- asking the model

class _Asker:
    """Questions to the model, several under way together, with the page told how far it is."""

    def __init__(self, update):
        self.update, self.total, self.done = update, 0, 0
        self.under_way: dict[int, str] = {}
        self.tell = threading.Lock()
        self.slow: set[int] = set()                   # questions the model took too long over (by id of their text)

    def one(self, user: str, max_tokens: int, essential: bool = False) -> dict | None:
        """One question; None when no usable answer comes. A question the model takes too long over does not end the
        work: it gives None and is noted in `slow`, so that the caller can ask it again in smaller pieces or go on
        without it. An `essential` question (nothing can go on without its answer) is asked once more, and ends the
        work when that takes too long too."""
        if _job["stop"]:
            return None
        key = id(user)
        with self.tell:
            self.total += 1
            self.under_way[key] = now_iso()
            self.update(questions=self.total, waitingSince=min(self.under_way.values()))
        try:
            for attempt in range(5):
                if _job["stop"]:
                    return None
                try:
                    got = assistant.chat(_SYSTEM, user, max_tokens=max_tokens)
                    return got if isinstance(got, dict) else None
                except ApiError as err:
                    if err.code == "llm_busy" and attempt < 4:
                        self.update(trouble="The model service says it is busy. The app waits and asks again.")
                        time.sleep(3 * (attempt + 1))
                    elif err.code == "llm_answer" and attempt < 1:
                        continue
                    elif err.code == "llm_answer":
                        self.update(trouble="Some answers of the model are not in the form the app asks for. Another model may do better: under Assistant, press Find a model that works.")
                        return None
                    elif err.code == "llm_down" and attempt < 2:
                        time.sleep(4 * (attempt + 1))  # the service did not answer for a moment: once more
                    elif err.code == "llm_slow" and essential and attempt < 1:
                        self.update(trouble="The model took too long over one request. It is asked once more.")
                    elif err.code == "llm_slow" and not essential:
                        self.slow.add(key)
                        self.update(trouble="The model took too long over one request. That part is asked again in smaller pieces, or left out.")
                        return None
                    else:
                        raise
            return None
        finally:
            with self.tell:
                self.under_way.pop(key, None)
                self.done += 1
                self.update(questionsDone=self.done, waitingSince=min(self.under_way.values()) if self.under_way else None)

    def many(self, questions: list[tuple[str, int]], after=None) -> list[dict | None]:
        """Several questions together; the answers in the order of the questions."""
        out: list[dict | None] = [None] * len(questions)
        local = assistant.settings()["mode"] == "local"
        with ThreadPoolExecutor(1 if local else ASK_AT_ONCE) as ex:
            sent = {ex.submit(self.one, q, m): i for i, (q, m) in enumerate(questions)}
            for fut in as_completed(sent):
                out[sent[fut]] = fut.result()         # an error that ends the asking (no service, no key) goes up from here
                if after:
                    after(sum(1 for o in out if o is not None), len(questions))
        return out


def _wanted(questions: list[str]) -> str:
    if not questions:
        return ""
    return "Questions the ontology must be able to answer:\n" + "\n".join(f"Q{i + 1}. {q}" for i, q in enumerate(questions)) + "\n\n"


def _parts_question(questions: list[str]) -> str:
    return ("Questions an ontology must be able to answer:\n" + "\n".join(f"Q{i + 1}. {q}" for i, q in enumerate(questions)) + "\n\n"
            "Many of them ask several things at once. Split each into its simple parts: a part asks one thing about one other thing "
            "(\"Which actions were taken for a case?\", \"Which outcome did an action have?\"). A question that asks one thing has one part: itself. "
            f"At most {MOST_PARTS} parts per question, each a short question in plain words that keeps the terms of the question.\n"
            'Answer as {"questions": [{"n": 1, "parts": ["...", "..."]}]}, one entry for every question.')


def _take_parts(questions: list[str], got: dict | None) -> list[list[str]]:
    """The parts of each question as the model split them; a question it did not split is its own one part."""
    said = {r["n"]: r.get("parts") for r in (got or {}).get("questions") or [] if isinstance(r, dict) and isinstance(r.get("n"), int)}
    out = []
    for i, q in enumerate(questions):
        parts = [" ".join(str(x).split())[:300] for x in (said.get(i + 1) or []) if isinstance(x, str) and len(str(x).split()) >= 3]
        out.append(parts[:MOST_PARTS] if parts else [q])
    return out


def _with_parts(questions: list[str], parts: list[list[str]]) -> list[str]:
    """Each question as the model is shown it: with its simple parts behind it where it has more than one."""
    return [q if len(ps) < 2 else f"{q} (in parts: " + " / ".join(ps) + ")" for q, ps in zip(questions, parts)]


def _field_question(names: list[str], files: list[str], questions: list[str]) -> str:
    return ("Documents of an organisation, by name:\n" + "; ".join(files[:40]) + "\n\nPhrases found in them, the most used first:\n" + "; ".join(names) + "\n\n" + _wanted(questions)
            + "Say in one or two sentences what field these documents are about, as the subject of an ontology: what kinds of thing it deals with. "
            "No names of people or companies.\n"
            'Answer as {"field": "..."}')


def _kinds_question(field: str, names: list[str], questions: list[str] | None = None) -> str:
    return (f"The field: {field}\n\n" + _wanted(questions or []) + "Phrases found in its documents, the most used first:\n" + "; ".join(names) + "\n\n"
            + "Name the 5 to 9 kinds of thing this field is about, so that most real concepts among the phrases fall under one of them. "
            + (f"Then add every further kind that a question above needs and that is not among them yet: what a question (or a part of it) asks about, and what it asks by, "
               f"must each fall under a kind, also when the documents seldom name it. Mark each of these added kinds with \"asked\": true; up to {MOST_ASKED_KINDS} of them. " if questions else "") +
            "A kind is a broad class named by one noun or short noun phrase in the singular, such as Material, Process step, Defect, Property, Equipment or Role: "
            "take the ones that fit THIS field. No \"or\" and no \"and\" in a name. "
            "Do not name a kind such as \"Other\" or \"Concept\", and none for the documents themselves or for the people who wrote them, unless the field is about those"
            + (" or a question above asks about them (then a kind such as Person, Role or Source is right)" if questions else "") + ".\n"
            'Answer as {"kinds": [{"name": "...", "about": "one sentence that says what belongs to it"' + (', "asked": false' if questions else "") + '}]}')


_NOT_A_CONCEPT = ("It is NOT a concept when it is:\n"
                  "- ordinary wording (small text, next step, good result), or a general word the field gives no meaning of its own (report, sample, result, test, temperature by itself);\n"
                  "- only a piece of a longer term in this list (Thickness beside Glue film thickness): keep the full term, not the piece;\n"
                  "- a whole statement (Adhesive causes glue bleed) or a verb (Adhesive sets);\n"
                  "- a unit of measure or a value (mm, newton, pass, fail), a date or a number;\n"
                  "- the name of a person, place or company, a product or order code, a piece of an address or signature;\n"
                  "- a word about the documents or the organisation itself (attachment, figure, page, arrow, batch, department), unless the field is about those.\n"
                  "Be strict: a few right concepts are worth more than many doubtful ones. When in doubt, it is not a concept.\n")


def _concepts_question(field: str, kinds: list[dict], cands: list[dict], questions: list[str] | None = None) -> str:
    lines = []
    for i, c in enumerate(cands):
        seen = " | ".join(e["text"][:assist_terms.EVIDENCE_CHARS] for e in c["evidence"][:2]) or "(no sentence)"
        lines.append(f"{i + 1}. {c['name']}" + (f" [the document says: {c['definition'][:200]}]" if _defined_here(c) else "") + f" :: {seen}")
    return (f"The field: {field}\n\n" + _wanted(questions or []) + "Kinds of thing in this field:\n" + "\n".join(f"- {k['name']}: {k['about']}" for k in kinds) + "\n\n"
            "Phrases found in the documents, each with sentences it stands in:\n" + "\n".join(lines) + "\n\n"
            + ("A phrase that one of the questions needs in order to be answered is a concept, when the sentences let you say what it is. " if questions else "") +
            "For each phrase decide whether it names a CONCEPT of this field: a thing, a sort of thing, a part, a material, a step, a fault, a property, a measure, a role or the like, "
            "which people of the field would define and say things about.\n" + _NOT_A_CONCEPT +
            'For a concept give: "kind", one of the kinds above exactly as written; "name", the term of the field in the singular (Paperback, not Paperbacks); '
            'and "definition", at most 25 words that say what it IS. '
            'Where the phrase is a piece of a fuller term that its sentence shows (Strength in "page pull strength"), give the fuller term as the name. '
            'A definition that only repeats the name says nothing: then it is not a concept here. '
            'Copy the document\'s own words where a sentence says what it is ("quoted": true); otherwise write the definition from the sentences ("quoted": false). '
            'When the sentences do not let you say what it is, it is not a concept here: set "concept": false.\n'
            'A phrase that names ONE particular thing rather than a sort of thing (one case, one report, one order or sample by its number, one named machine or site) is an individual: '
            'give it "individual": true and the kind it is one of.\n'
            'Answer as {"terms": [{"n": 1, "concept": true, "kind": "...", "name": "...", "definition": "...", "quoted": false, "individual": false}]}, one entry for every phrase.')


def _tree_question(kind: dict, concepts: list[dict]) -> str:
    return (f"Concepts of the kind \"{kind['name']}\" ({kind['about']}), with what they mean:\n"
            + "\n".join(f"{i + 1}. {c['name']}: {c['definition']}" for i, c in enumerate(concepts)) + "\n\n"
            "For each concept say which OTHER concept of this list it is a narrower sort of (every X is a Y), by the number of that concept, or 0 when there is none. "
            'Only "is a sort of": not "is a part of", not "is caused by", not "is used with". When in doubt, 0.\n'
            'Answer as {"under": [{"n": 1, "of": 0}]}, one entry for every concept.')


def _relations_question(field: str, kinds: list[dict], by_kind: dict, sentences: list[str], questions: list[str] | None = None) -> str:
    return (f"The field: {field}\n\n" + _wanted(questions or []) + "Kinds of thing, each with some of its concepts:\n"
            + "\n".join(f"- {k['name']}: {', '.join(c['name'] for c in by_kind.get(k['name'], [])[:8]) or '(none yet)'}" for k in kinds) + "\n\n"
            "Sentences from the documents:\n" + "\n".join(f"{i + 1}. {s}" for i, s in enumerate(sentences)) + "\n\n"
            f"Name up to {MOST_RELATIONS} relations between the kinds that these sentences show: how a thing of one kind is connected to a thing of another (or of the same kind), "
            'such as "has cause" from Defect to Cause, or "is measured by" from Property to Test. Give each a short name of two or three words in small letters, '
            "the kind it goes from and the kind it goes to (exactly as written above), what it means in one sentence, and the number of one sentence that shows it. "
            "Use each name once; no vague name such as \"has relation\" or \"is related to\". "
            + ("A relation may also rest on a question: one that a question needs in order to be answered. Then give the number of that question as \"question\" and 0 as \"sentence\". "
               "Leave out a relation that neither a sentence shows nor a question needs.\n" if questions else "Leave out a relation that no sentence shows.\n") +
            'Answer as {"relations": [{"name": "has cause", "from": "...", "to": "...", "meaning": "...", "sentence": 1, "question": 0}]}')


_TYPES = {"text": "xsd:string", "date": "xsd:date", "number": "xsd:decimal", "yes/no": "xsd:boolean"}


def _shown(kinds: list[dict], by_kind: dict, relations: list[dict], attributes: list[dict] | None, most: int = 8) -> str:
    return ("A first ontology has these kinds of thing, each with some of its concepts:\n"
            + "\n".join(f"- {k['name']}: {', '.join(c['name'] for c in by_kind.get(k['name'], [])[:most]) or '(none yet)'}" for k in kinds) + "\n\n"
            "these relations between the kinds:\n" + ("\n".join(f"- {r['from']} --{r['name']}--> {r['to']}" for r in relations) or "(none)") + "\n\n"
            "and these attributes (a value a thing of the kind has):\n" + ("\n".join(f"- {a['of']} . {a['name']} ({a.get('type') or 'text'})" for a in attributes or []) or "(none)") + "\n\n")


_HOW_TO_ADD = ("A relation connects a thing of one kind to a thing of another kind (or of the same kind): give the kind it goes from and the kind it goes to, exactly as written, "
               "a short name of two or three words in small letters (has cause, is measured by), and what it means in one sentence. "
               "An attribute holds a plain value of a thing: a date or time, a number or measured value, a status, a name or free text. Give the kind it belongs to as \"of\", "
               "a short name in small letters (date, status, measured value), its \"type\" (text, date, number or yes/no), and what it means. "
               "Use each name once; no vague name such as \"has relation\" or \"is related to\". ")


def _asked_relations_question(kinds: list[dict], by_kind: dict, relations: list[dict], parts: list[str]) -> str:
    return (_shown(kinds, by_kind, relations, None)
            + "It must be able to answer these simple questions:\n" + "\n".join(f"P{i + 1}. {q}" for i, q in enumerate(parts)) + "\n\n"
            "For each question that the relations above cannot answer yet, name what it needs: a relation, or an attribute when it asks for a value (when, how much, which status). "
            + _HOW_TO_ADD + "Give the number of the question as \"part\". "
            f"Up to {MOST_ASKED_RELATIONS} relations and {MOST_ASKED_ATTRIBUTES} attributes. "
            "Leave out a question that is answered already, and one for which no kind above fits.\n"
            'Answer as {"relations": [{"name": "has outcome", "from": "...", "to": "...", "meaning": "...", "part": 1}], '
            '"attributes": [{"name": "date", "of": "...", "type": "date", "meaning": "...", "part": 2}]}')


def _gaps_question(kinds: list[dict], by_kind: dict, relations: list[dict], attributes: list[dict], gaps: list[dict]) -> str:
    return (_shown(kinds, by_kind, relations, attributes)
            + "It cannot answer these simple questions yet; behind each stands what is said to be missing:\n"
            + "\n".join(f"G{i + 1}. {g['text']} [missing: {g.get('missing') or 'not covered'}]" for i, g in enumerate(gaps)) + "\n\n"
            "For each question propose the smallest addition that lets it be answered. Use a kind that is there where one fits; propose a new kind only where none does "
            "(a broad class named by one noun or short noun phrase in the singular; Person, Role, Source or Requirement are fine where a question asks for them), with one sentence on what belongs to it. "
            "A relation may go from or to a kind you propose. " + _HOW_TO_ADD +
            "Give the number of the question as \"gap\" with everything you propose. "
            "Where a question cannot be answered by any kind, relation or attribute (it asks what is absent, or for a judgement), propose nothing for it.\n"
            'Answer as {"kinds": [{"name": "...", "about": "...", "gap": 1}], "relations": [{"name": "...", "from": "...", "to": "...", "meaning": "...", "gap": 1}], '
            '"attributes": [{"name": "...", "of": "...", "type": "date", "meaning": "...", "gap": 2}]}')


def _coverage_question(parts: list[str], kinds: list[dict], by_kind: dict, relations: list[dict], attributes: list[dict] | None = None) -> str:
    return (_shown(kinds, by_kind, relations, attributes, most=25)
            + "Questions it should be able to answer:\n" + "\n".join(f"Q{i + 1}. {q}" for i, q in enumerate(parts)) + "\n\n"
            "For each question say whether data described with this ontology could answer it. It can when there is a kind or concept for what the question asks about, "
            "and either a relation that connects it to a kind or concept for what it asks by, or an attribute that holds the value asked for. "
            "Give \"covered\" (true or false), \"how\": the kinds, relations and attributes that answer it, in a few words, "
            "and for a question that is not covered \"missing\": what is lacking, in a few words (for example: no concept for supplier; no relation from Defect to Machine).\n"
            'Answer as {"questions": [{"n": 1, "covered": true, "how": "Defect --has cause--> Cause", "missing": ""}]}, one entry for every question.')


def _covered(questions: list[str], parts: list[list[str]], got: dict | None) -> list[dict]:
    """What the model said of every part, put together per question: a question is covered when all its parts are."""
    said = {r["n"]: r for r in (got or {}).get("questions") or [] if isinstance(r, dict) and isinstance(r.get("n"), int)}
    out, n = [], 0
    for q, ps in zip(questions, parts):
        rows = []
        for text in ps:
            n += 1
            r = said.get(n)
            rows.append({"text": text, "covered": None if r is None else bool(r.get("covered")), "how": " ".join(str((r or {}).get("how") or "").split())[:400],
                         "missing": " ".join(str((r or {}).get("missing") or "").split())[:200]})
        states = [r["covered"] for r in rows]
        out.append({"question": q, "covered": False if False in states else None if None in states else True,
                    "how": "; ".join(dict.fromkeys(r["how"] for r in rows if r["covered"] and r["how"]))[:600],
                    "missing": "; ".join(dict.fromkeys(r["missing"] or "not covered" for r in rows if r["covered"] is False))[:300],
                    "parts": rows if len(rows) > 1 else []})
    return out


def _key(text: str) -> str:
    return assist_terms._key(text)


def _defined_here(c: dict) -> bool:
    """Whether the definition the scan holds for a phrase really is this phrase's: one of its sentences names the phrase
    and goes straight on to say what it is. (The scan sometimes hangs the definition of "cover warp" on "cover".)"""
    if not c.get("definition"):
        return False
    names = [c["name"], *c.get("also", [])]
    for e in c.get("evidence") or []:
        for name in names:
            if re.search(r"(?<![\w-])" + r"\s+".join(re.escape(w) for w in name.split()) + r"s?(?:\s*\([^)]{1,40}\))?\s*(?:,[^,]{3,60},\s*)?(?:is|are|means|refers to|denotes|ist|sind|bedeutet|bezeichnet|:|–|—)(?![\w-])", e["text"], re.I):
                return True
    return False


_CODE = re.compile(r"^(?=[^\s]*\d{3})[A-Za-z]{0,6}[\-_./]?\d[\w\-./]*$")


def _one_thing(name: str) -> bool:
    """A name that is a number or code (LB240117.03, 310455/310455) names one particular thing, not a sort of thing."""
    return bool(_CODE.match(name.strip()))


def _clean_name(name: str) -> str:
    name = " ".join(str(name or "").split()).strip(" .,;:\"'“”‘’")
    return name[:1].upper() + name[1:] if name[:1].islower() else name


# ---------------------------------------------------------------- the job

def _run(root: Path) -> None:
    try:
        st = _load(root)
        field = st["field"]
        wanted = st.get("questions_asked") or []
        # 1. read the files for phrases
        per_file: list[tuple[str, dict]] = []
        files = st["files"]
        for n, f in enumerate(files):
            if _job["stop"]:
                break
            _update(root, doing=f"Reading {f['name']}", percent=int(30 * n / max(1, len(files))))
            try:
                got = readings.scan_cached(root, f["name"], f["sha"], lambda f=f: (_dir(root) / "in" / f["id"]).read_bytes())
                per_file.append((f["name"], got))
                f.update({"state": "read", "terms": sum(1 for c in got["terms"] if not c["weak"])})
            except ApiError as err:
                f.update({"state": "failed", "error": err.detail})
            except Exception as err:                 # noqa: BLE001  (one file that cannot be read does not end the others)
                f.update({"state": "failed", "error": str(err).splitlines()[0][:240] if str(err) else type(err).__name__})
            _update(root, files=files)
        if _job["stop"]:
            _update(root, status="stopped", doing=None, finished=now_iso(), waitingSince=None)
            return
        if not per_file:
            raise ApiError(422, "empty", "None of the files could be read.")
        pooled = readings.pool(per_file)
        # what the documents define first, then by how much speaks for a phrase; faint ones have their turn while there is room
        cands = sorted(pooled, key=lambda t: (not t["definition"], t["weak"], -t["score"]))[:MOST_CANDIDATES]
        if not cands:
            raise ApiError(422, "empty", "The files hold no phrases that could be terms.")
        ask = _Asker(lambda **changes: _update(root, **changes))
        guessed = False
        # the questions the ontology should answer, each split into its simple parts: a kind and a relation is sought for every part
        asked = wanted
        parts = [[q] for q in wanted]
        if wanted:
            _update(root, step="kinds", percent=31, doing="Asking the model for the simple parts of the questions")
            parts = _take_parts(wanted, ask.one(_parts_question(wanted), 60 * MOST_PARTS * len(wanted) + 400))
            wanted = _with_parts(asked, parts)
        flat = [(i, p) for i, ps in enumerate(parts) for p in ps]
        if len(field) < 8:
            # nobody said what the ontology is about: the model says what the documents are about, and the person sees it
            _update(root, step="kinds", percent=31, doing="Asking the model what the documents are about")
            got = ask.one(_field_question([c["name"] for c in cands[:120]], [f["name"] for f in files], wanted), 300)
            said = " ".join(str((got or {}).get("field") or "").split())[:600]
            field, guessed = (said, True) if len(said) >= 8 else ("The subject matter of these documents.", True)
            _update(root, field=field, fieldGuessed=True)
        # 2. the kinds of thing the field is about
        _update(root, step="kinds", percent=32, doing="Asking the model what kinds of thing the field is about")
        got = ask.one(_kinds_question(field, [c["name"] for c in cands[:120]], wanted), 900, essential=True)
        kinds, seen = [], set()
        for k in (got or {}).get("kinds") or []:
            name = _clean_name(k.get("name") if isinstance(k, dict) else "")
            if name and not _NOT_A_KIND.match(name) and _key(name) not in seen and len(name.split()) <= 4:
                seen.add(_key(name))
                kinds.append({"name": name, "about": " ".join(str(k.get("about") or "").split())[:240], **({"asked": True} if wanted and k.get("asked") is True else {})})
        kinds = [k for k in kinds if not k.get("asked")][:MOST_KINDS] + [k for k in kinds if k.get("asked")][:MOST_ASKED_KINDS]
        if len(kinds) < 2:
            raise ApiError(502, "llm_answer", "The model did not name the kinds of thing the field is about. Another model may do better: under Assistant, press Find a model that works.")
        # 3. which phrases are concepts, of which kind, and what they mean
        _update(root, step="concepts", percent=36, kinds=kinds, doing=f"Asking the model about {len(cands)} phrases")
        groups = [cands[i:i + PER_ASK] for i in range(0, len(cands), PER_ASK)]
        asks = [(_concepts_question(field, kinds, g, wanted), 110 * len(g) + 400) for g in groups]
        answers = ask.many(asks, after=lambda done, total: _update(root, percent=36 + int(44 * done / max(1, total))))
        # a group the model took too long over is asked again in two halves, and those once more: a smaller request is
        # answered sooner. What is too slow even then is left out; the rest of the draft stands.
        for _ in range(2):
            late = [i for i, (q, _m) in enumerate(asks) if answers[i] is None and id(q) in ask.slow]
            if not late or _job["stop"]:
                break
            halves = [h for i in late for h in (groups[i][:(len(groups[i]) + 1) // 2], groups[i][(len(groups[i]) + 1) // 2:]) if h]
            if all(len(groups[i]) < 2 for i in late):
                break
            keep = [i for i in range(len(groups)) if i not in set(late)]
            _update(root, doing=f"The model was slow: asking again about {sum(len(h) for h in halves)} phrases in smaller pieces")
            more = [(_concepts_question(field, kinds, g, wanted), 110 * len(g) + 400) for g in halves]
            got_more = ask.many(more)
            groups = [groups[i] for i in keep] + halves
            answers = [answers[i] for i in keep] + got_more
            asks = [asks[i] for i in keep] + more
        left_out = sum(len(g) for g, (q, _m), a in zip(groups, asks, answers) if a is None and id(q) in ask.slow)
        by_kind_name = {_key(k["name"]): k["name"] for k in kinds}
        concepts: dict[str, dict] = {}
        judged = unanswered = 0
        for group, got in zip(groups, answers):
            rows = (got or {}).get("terms")
            if not isinstance(rows, list):
                unanswered += len(group)
                continue
            for r in rows:
                if not isinstance(r, dict) or not isinstance(r.get("n"), int) or not 1 <= r["n"] <= len(group):
                    continue
                judged += 1
                c = group[r["n"] - 1]
                kind = by_kind_name.get(_key(str(r.get("kind") or "")))
                name = _clean_name(r.get("name") or c["name"])
                meaning = " ".join(str(r.get("definition") or "").split())
                if not r.get("concept") or not kind or not name or len(meaning.split()) < 3 or len(name.split()) > 7:
                    continue
                if _defined_here(c) and _key(name) == _key(c["name"]):
                    meaning, origin = c["definition"], "document"       # the document's own definition stands
                else:
                    text = " ".join(e["text"] for e in c["evidence"])
                    origin = "document" if r.get("quoted") and assist_terms.said_there(meaning, text) else "assistant"
                k = _key(name)
                k = next((x for x in (k, k + "s", k[:-1] if k.endswith("s") and len(k) > 4 else k) if x in concepts), k)      # "Returned volume" and "Returned volumes" are one
                old = concepts.get(k)
                if old is None or (origin == "document" and old["origin"] != "document"):
                    concepts[k] = {"id": hashlib.sha256(k.encode("utf-8")).hexdigest()[:10], "name": name, "kind": kind, "definition": meaning[:400], "origin": origin, "parent": None,
                                   "individual": r.get("individual") is True or _one_thing(name),
                                   "also": sorted({a for a in [c["name"], *c.get("also", [])] if _key(a) != k})[:6], "evidence": c["evidence"][:3], "files": c.get("files") or [],
                                   "count": c.get("count") or 0, "alone": c.get("alone", c.get("count") or 0), "lang": c.get("lang") or "en", "score": c.get("score") or 0}
                elif old is not None:
                    old["also"] = sorted({*old["also"], *[a for a in [c["name"]] if _key(a) != k]})[:6]
                    old["count"] += c.get("count") or 0
        concepts = _sift(concepts, kinds)
        if not concepts:
            raise ApiError(502, "llm_answer", "The model named no concepts." + (" Its answers were not in the form the app asks for." if unanswered else "") + " Another model may do better.")
        kinds = [k for k in kinds if k.get("asked") or any(c["kind"] == k["name"] for c in concepts.values())]      # a kind the questions need stays, also while empty
        by_kind: dict[str, list[dict]] = {k["name"]: sorted((c for c in concepts.values() if c["kind"] == k["name"]), key=lambda c: -c["score"]) for k in kinds}
        _write_result(root, field, kinds, concepts, [], per_file, partial=True)
        if left_out:
            _update(root, trouble=f"The model took too long over {left_out} of {len(cands)} phrases, also when asked in smaller pieces. They are left out; the draft is made from the rest. A faster model takes them all.")
        # 4. which concept is a sort of which, within each kind
        _update(root, step="tree", percent=82, doing="Asking the model which concept is a sort of which")
        with_tree = [k for k in kinds if 3 <= len(by_kind[k["name"]])]
        try:
            answers = ask.many([(_tree_question(k, by_kind[k["name"]][:60]), 30 * min(60, len(by_kind[k["name"]])) + 300) for k in with_tree]) if not _job["stop"] else []
        except ApiError as err:
            answers = []
            _update(root, trouble=f"The tree could not be asked for: {err.detail} The concepts are there without it.")
        lacks = {"tree": bool(with_tree) and not _job["stop"] and 2 * sum(1 for a in (answers or [None] * len(with_tree)) if not isinstance((a or {}).get("under"), list)) >= len(with_tree)}      # what the model left unanswered
        for k, got in zip(with_tree, answers):
            group = by_kind[k["name"]][:60]
            up = {}
            for r in (got or {}).get("under") or []:
                if isinstance(r, dict) and isinstance(r.get("n"), int) and isinstance(r.get("of"), int) and 1 <= r["n"] <= len(group) and 1 <= r["of"] <= len(group) and r["n"] != r["of"]:
                    up[r["n"] - 1] = r["of"] - 1
            for child, parent in up.items():
                at, ring = parent, False
                for _ in range(len(group)):          # nothing may end up under itself
                    if at == child:
                        ring = True
                        break
                    if at not in up:
                        break
                    at = up[at]
                if not ring and not group[parent].get("individual") and not group[child].get("individual"):
                    group[child]["parent"] = group[parent]["id"]
        # a concept the model puts under a longer one whose name contains it ("Thickness" under "Glue film thickness", "Hinge" under
        # "Hinge crack") is a piece of that name, not a narrower sort of it
        by_id = {c["id"]: c for c in concepts.values()}
        pieces = set()
        for c in concepts.values():
            up_ = by_id.get(c["parent"] or "")
            if up_ is not None and c["origin"] != "document":
                mine, theirs = c["name"].lower().split(), up_["name"].lower().split()
                if len(mine) < len(theirs) and (theirs[-len(mine):] == mine or theirs[:len(mine)] == mine):
                    pieces.add(c["id"])
        if pieces:
            for c in concepts.values():
                if c["parent"] in pieces:
                    c["parent"] = None
            concepts = {k: c for k, c in concepts.items() if c["id"] not in pieces}
            by_kind = {k["name"]: sorted((c for c in concepts.values() if c["kind"] == k["name"]), key=lambda c: -c["score"]) for k in kinds}
        _write_result(root, field, kinds, concepts, [], per_file, partial=True)
        # 5. how the kinds are connected, from sentences that name concepts of two of them
        relations = []
        attributes: list[dict] = []
        if not _job["stop"]:
            _update(root, step="relations", percent=92, doing="Asking the model how the kinds are connected")
            names = sorted(((c["name"].lower(), c["kind"]) for c in concepts.values() if len(c["name"]) >= 4), key=lambda x: -len(x[0]))
            picked, seen_s = [], set()
            for c in sorted(concepts.values(), key=lambda c: -c["score"]):
                for e in c["evidence"]:
                    text = " ".join(e["text"].split())
                    low = text.lower()
                    if text in seen_s or not 25 <= len(text) <= 320:
                        continue
                    kinds_here = {kind for name, kind in names if name in low}
                    named = sum(1 for name, _ in names if name in low)
                    if named >= 2 and len(kinds_here) >= 1:
                        seen_s.add(text)
                        picked.append((len(kinds_here), text))
            sentences = [t for _, t in sorted(picked, key=lambda x: -x[0])[:40]]
            if len(sentences) >= 2 or wanted:
                try:
                    got = ask.one(_relations_question(field, kinds, by_kind, sentences, wanted), 1400)
                except ApiError as err:
                    got = None
                    _update(root, trouble=f"The relations could not be asked for: {err.detail} The concepts are there without them.")
                lacks["relations"] = not isinstance((got or {}).get("relations"), list) and not _job["stop"]      # no answer, or none in the form asked for
                relations = _take_relations(got, by_kind_name, by_kind, sentences, asked, None, set())[:MOST_RELATIONS]
            if flat:
                # what the parts of the questions still need: a relation for each, whether or not a sentence shows it
                try:
                    got = ask.one(_asked_relations_question(kinds, by_kind, relations, [p for _, p in flat]), 2400)
                except ApiError as err:
                    got = None
                    _update(root, trouble=f"The relations the questions need could not be asked for: {err.detail}")
                lacks["asked"] = not isinstance((got or {}).get("relations"), list) and not _job["stop"]
                more = _take_relations(got, by_kind_name, by_kind, [], asked, [asked[i] for i, _ in flat], {r["name"] for r in relations})
                relations += more[:MOST_ASKED_RELATIONS]
                attributes = _take_attributes(got, by_kind_name, by_kind, [asked[i] for i, _ in flat], "part", {r["name"] for r in relations})[:MOST_ASKED_ATTRIBUTES]
        # 6. which of the questions the draft can answer, and what is lacking for the others
        coverage = []
        if wanted and not _job["stop"]:
            _update(root, step="coverage", percent=97, doing="Asking the model which questions the draft can answer")
            try:
                got = ask.one(_coverage_question([p for _, p in flat], kinds, by_kind, relations, attributes), 60 * len(flat) + 400)
            except ApiError as err:
                got = None
                _update(root, trouble=f"Whether the questions are covered could not be asked: {err.detail}")
            coverage = _covered(asked, parts, got)
            silent = sum(1 for c in coverage for x in (c["parts"] or [c]) if x["covered"] is None)
            lacks["coverage"] = not _job["stop"] and (got is None or 2 * silent >= max(1, len(flat)))
        _write_result(root, field, kinds, concepts, relations, per_file, partial=False, coverage=coverage, questions=asked, parts=parts, attributes=attributes)
        _update(root, status="stopped" if _job["stop"] else "done", step="done", percent=100, doing=None, finished=now_iso(), waitingSince=None,
                judged=judged, unanswered=unanswered, candidates=len(cands), weak=[] if _job["stop"] else _weak(unanswered, len(cands), lacks))
    except ApiError as err:
        _update(root, status="failed", error=err.detail, doing=None, finished=now_iso(), waitingSince=None)
    except Exception as err:                         # noqa: BLE001  (the job must end with a message, whatever went wrong)
        try:
            _update(root, status="failed", error=str(err).splitlines()[0][:300] if str(err) else type(err).__name__, doing=None, finished=now_iso(), waitingSince=None)
        except Exception:                            # noqa: BLE001
            pass


def _weak(unanswered: int, candidates: int, lacks: dict) -> list[str]:
    """Why a finished draft is poorer than it should be, where the cause is the model: what it left unanswered. Empty
    when the model answered what it was asked; a thin draft from thin documents is not the model's doing."""
    why = []
    if unanswered >= 3 and unanswered >= 0.15 * max(1, candidates):
        why.append(f"it gave no usable answer for {unanswered} of {candidates} phrases")
    if lacks.get("tree"):
        why.append("it did not say which concept is a sort of which")
    if lacks.get("relations"):
        why.append("it did not answer how the kinds are connected")
    if lacks.get("asked"):
        why.append("it did not answer what the questions need")
    if lacks.get("coverage"):
        why.append("it did not say which questions are covered")
    return why


def _take_relations(got: dict | None, by_kind_name: dict, by_kind: dict, sentences: list[str], questions: list[str], of_part: list[str] | None, taken: set) -> list[dict]:
    """The relations of one answer that hold up: between two kinds that are there, with a name that says something, and resting
    on a sentence that was shown or on a question that needs it. `of_part`: the question each numbered part belongs to."""
    out = []
    for r in (got or {}).get("relations") or []:
        if not isinstance(r, dict):
            continue
        a, b = by_kind_name.get(_key(str(r.get("from") or ""))), by_kind_name.get(_key(str(r.get("to") or "")))
        name = " ".join(str(r.get("name") or "").lower().split())
        n, q, part = r.get("sentence"), r.get("question"), r.get("part")
        on_sentence = isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(sentences)
        question = ""
        if of_part is not None:
            question = of_part[part - 1] if isinstance(part, int) and not isinstance(part, bool) and 1 <= part <= len(of_part) else ""
        elif isinstance(q, int) and not isinstance(q, bool) and 1 <= q <= len(questions):
            question = questions[q - 1]
        if not a or not b or not re.fullmatch(r"[a-zäöüß][a-zäöüß \-]{2,40}", name) or len(name.split()) > 4 or name in taken:
            continue
        if re.fullmatch(r"(?:has|is|are)?\s*(?:a |an )?(?:relation|related|relates|relationship|connected|connection|associated|association)(?: to| with)?", name):
            continue                      # a name that says nothing
        if re.fullmatch(r"(?:is |are )?(?:a |an )?(?:kind|sort|type|subclass|subtype)s? of", name):
            continue                      # "is a kind of" is what the tree says already
        if a not in by_kind or b not in by_kind or not (on_sentence or question):
            continue                      # a relation must rest on a sentence that was shown, or on a question that needs it
        taken.add(name)
        out.append({"id": hashlib.sha256(f"{name}|{a}|{b}".encode()).hexdigest()[:10], "name": name, "from": a, "to": b,
                    "meaning": " ".join(str(r.get("meaning") or "").split())[:240], "evidence": sentences[n - 1] if on_sentence else "",
                    "question": question if not on_sentence else ""})
    return out


def _take_attributes(got: dict | None, by_kind_name: dict, by_kind: dict, of_part: list[str], key: str, taken: set) -> list[dict]:
    """The attributes of one answer that hold up: of a kind that is there, with a name that says something and a type the app knows."""
    out = []
    for r in (got or {}).get("attributes") or []:
        if not isinstance(r, dict):
            continue
        of = by_kind_name.get(_key(str(r.get("of") or "")))
        name = " ".join(str(r.get("name") or "").lower().split())
        n = r.get(key)
        kind = str(r.get("type") or "text").strip().lower()
        if not of or of not in by_kind or not re.fullmatch(r"[a-zäöüß][a-zäöüß \-]{1,40}", name) or len(name.split()) > 4 or name in taken:
            continue
        taken.add(name)
        out.append({"id": hashlib.sha256(f"{name}|{of}".encode()).hexdigest()[:10], "name": name, "of": of, "type": kind if kind in _TYPES else "text",
                    "meaning": " ".join(str(r.get("meaning") or "").split())[:240],
                    "question": of_part[n - 1] if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(of_part) else ""})
    return out


_UNIT = re.compile(r"^(?:[A-Za-z°µ%]{1,3}(?:[/·][A-Za-z²³]{1,4})?|(?:milli|centi|kilo|micro)?(?:metres?|meters?|grams?|gramm|litres?|liters?|newtons?|pascals?|seconds?|sekunden?)|degrees?|percent|prozent)$", re.I)


def _sift(concepts: dict, kinds: list[dict]) -> dict:
    """What the model let through that rules can tell is no concept of its own: a name that is one of the kinds, a
    statement or a verb, a unit of measure, and a piece of a longer concept that the documents hardly ever use by itself."""
    from ontodesk.core import termscan
    kind_names = {_key(k["name"]) for k in kinds} | {_key(k["name"]) + "s" for k in kinds}
    names = {k: c["name"].lower().split() for k, c in concepts.items()}
    out = {}
    for k, c in concepts.items():
        words = names[k]
        if k in kind_names or _UNIT.match(c["name"].strip()):
            continue
        try:
            if not termscan._nameable(c["name"], c.get("lang") if c.get("lang") in ("en", "de") else "en"):
                continue
        except Exception:                             # noqa: BLE001  (without the language parts the name is taken as it is)
            pass
        longer = [o for o, w in names.items() if o != k and len(w) > len(words) and w[-len(words):] == words]
        if longer and c["origin"] != "document" and (c.get("alone") or 0) <= 0.2 * max(1, c.get("count") or 0):
            continue                                  # "Thickness" beside "Glue film thickness", and never by itself in the text
        out[k] = c
    return out


def _write_result(root: Path, field: str, kinds: list[dict], concepts: dict, relations: list[dict], per_file: list, partial: bool, coverage: list | None = None,
                  questions: list | None = None, parts: list | None = None, attributes: list | None = None) -> None:
    d = _dir(root)
    d.mkdir(parents=True, exist_ok=True)
    rows = sorted(concepts.values(), key=lambda c: (c["kind"], -c["score"], c["name"].lower()))
    wsmod.atomic_write(d / "result.json", json.dumps({"field": field, "kinds": kinds, "concepts": rows, "relations": relations, "attributes": attributes or [], "files": [n for n, _ in per_file],
                                                      "made": now_iso(), "partial": partial, "questions": questions or [], "parts": parts or [], "coverage": coverage or [],
                                                      "fieldGuessed": bool(_load(root).get("fieldGuessed"))}, ensure_ascii=False).encode("utf-8"))


def result() -> dict:
    try:
        return json.loads((_dir() / "result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"field": "", "kinds": [], "concepts": [], "relations": [], "attributes": [], "files": [], "partial": False, "questions": [], "coverage": []}


def _as_it_stands(body: dict) -> tuple[list[dict], dict, list[dict], list[dict]]:
    """The draft as the page holds it: kinds with the names of their concepts, relations, attributes."""
    kinds = [{"name": _clean_name(k.get("name")), "about": " ".join(str(k.get("about") or "").split())[:240]} for k in body.get("kinds") or [] if isinstance(k, dict) and _clean_name(k.get("name"))]
    by_kind = {_clean_name(k.get("name")): [{"name": str(n)} for n in (k.get("concepts") or []) if isinstance(n, str)] for k in body.get("kinds") or [] if isinstance(k, dict) and _clean_name(k.get("name"))}
    relations = [{"name": str(r.get("name") or ""), "from": str(r.get("from") or ""), "to": str(r.get("to") or "")} for r in body.get("relations") or [] if isinstance(r, dict)]
    attributes = [{"name": str(a.get("name") or ""), "of": str(a.get("of") or ""), "type": str(a.get("type") or "text")} for a in body.get("attributes") or [] if isinstance(a, dict)]
    return kinds, by_kind, relations, attributes


def _once(user: str, max_tokens: int) -> dict | None:
    for attempt in range(3):
        try:
            got = assistant.chat(_SYSTEM, user, max_tokens=max_tokens)
            return got if isinstance(got, dict) else None
        except ApiError as err:
            if err.code not in ("llm_busy", "llm_answer", "llm_down") or attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    return None


def coverage_again(body: dict) -> dict:
    """Whether the questions are covered by the draft as the person has changed it. `kinds`: [{name, concepts: [names]}],
    `relations`: [{name, from, to}], `attributes`: [{name, of, type}]. One question to the model; nothing is stored."""
    got = result()
    questions = got.get("questions") or []
    if not questions:
        raise ApiError(422, "bad_request", "This draft has no questions to check.")
    parts = got.get("parts") or []
    if len(parts) != len(questions):
        parts = [[q] for q in questions]
    kinds, by_kind, relations, attributes = _as_it_stands(body)
    flat = [p for ps in parts for p in ps]
    said = _once(_coverage_question(flat, kinds, by_kind, relations, attributes), 60 * len(flat) + 400)
    return {"coverage": _covered(questions, parts, said)}


def close_gaps(body: dict) -> dict:
    """What would let the open parts of the questions be answered: kinds, relations and attributes the model proposes for
    them. `gaps`: [{text, missing, question}], with the draft as it stands. Proposals only; nothing is stored."""
    gaps = [{"text": " ".join(str(g.get("text") or "").split())[:300], "missing": " ".join(str(g.get("missing") or "").split())[:200], "question": str(g.get("question") or "")}
            for g in body.get("gaps") or [] if isinstance(g, dict) and str(g.get("text") or "").strip()][:60]
    if not gaps:
        raise ApiError(422, "bad_request", "There is no open question to close.")
    kinds, by_kind, relations, attributes = _as_it_stands(body)
    got = _once(_gaps_question(kinds, by_kind, relations, attributes, gaps), 4000)
    if got is None:
        raise ApiError(502, "llm_answer", "The model gave no usable proposals. Another model may do better.")
    of_gap = [g["question"] or g["text"] for g in gaps]

    def why(r):
        n = r.get("gap")
        return of_gap[n - 1] if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(of_gap) else ""
    have = {_key(k["name"]) for k in kinds}
    new_kinds = []
    for k in got.get("kinds") or []:
        name = _clean_name(k.get("name") if isinstance(k, dict) else "")
        if name and not _NOT_A_KIND.match(name) and _key(name) not in have and len(name.split()) <= 4 and len(new_kinds) < MOST_ASKED_KINDS:
            have.add(_key(name))
            new_kinds.append({"name": name, "about": " ".join(str(k.get("about") or "").split())[:240], "asked": True, "question": why(k)})
    names = {_key(k["name"]): k["name"] for k in [*kinds, *new_kinds]}
    there = {n: [] for n in names.values()}
    taken = {r["name"] for r in relations} | {a["name"] for a in attributes}
    rels = _take_relations({"relations": [{**r, "part": r.get("gap")} for r in got.get("relations") or [] if isinstance(r, dict)]}, names, there, [], [], of_gap, taken)[:MOST_ASKED_RELATIONS]
    attrs = _take_attributes(got, names, there, of_gap, "gap", taken)[:MOST_ASKED_ATTRIBUTES]
    used = {r["from"] for r in rels} | {r["to"] for r in rels} | {a["of"] for a in attrs}
    return {"kinds": [k for k in new_kinds if k["name"] in used], "relations": rels, "attributes": attrs}      # a new kind nothing uses closes no gap


# ---------------------------------------------------------------- writing what was confirmed

def _lit(text: str) -> str:
    return Literal(text, lang=vocab.LANG).n3()


def _plain(text: str) -> str:
    return Literal(text).n3()


def write(body: dict, dry: bool = False) -> dict:
    """Write the confirmed draft as a new ontology file (`dry`: only say what would be written; nothing is changed). `kinds`: [{name, about}], `concepts`: [{id, name, kind,
    definition, parent (id of another concept) …}], `relations`: [{name, from, to, meaning, evidence}], each as the
    person left them. `vocabulary`: also add the kinds and concepts as terms, with their tree."""
    root = store.WORKSPACE.root
    if root is None:
        raise ApiError(400, "no_workspace", "Writing an ontology needs a workspace.")
    kinds = [k for k in body.get("kinds") or [] if isinstance(k, dict) and _clean_name(k.get("name"))]
    concepts = [c for c in body.get("concepts") or [] if isinstance(c, dict) and _clean_name(c.get("name"))]
    if not kinds or not concepts:
        raise ApiError(422, "bad_request", "There is nothing to write: keep at least one kind and one concept.")
    path, _, ns, _ = promote._target({"new": body.get("file") or "base-ontology.ttl", "namespace": body.get("namespace") or ""})
    taken: set[str] = set()

    def local(name: str, kind: str) -> str:
        base, n = promote._local(_clean_name(name), kind) or "Thing", 1
        while (base if n == 1 else f"{base}{n}").lower() in taken:
            n += 1
        out = base if n == 1 else f"{base}{n}"
        taken.add(out.lower())
        return out

    def ref(name: str) -> str:
        return ":" + name if re.fullmatch(r"[A-Za-z_][\w\-]*", name) else f"<{ns}{name}>"
    kind_at = {}
    for k in kinds:
        kind_at[_key(_clean_name(k["name"]))] = local(k["name"], "class")
    kept = [c for c in concepts if _key(_clean_name(c.get("kind") or "")) in kind_at]
    at = {c["id"]: local(c["name"], "class") for c in kept if c.get("id")}
    single = {c["id"] for c in kept if c.get("id") and c.get("individual")}
    # as terms of the vocabulary too, with the tree: the two stay one picture
    term_of: dict[str, str] = {}
    new_terms: list[str] = []
    added_terms = 0
    if body.get("vocabulary") and not dry:
        vocab.choose(body.get("vocabularyFile"))        # the vocabulary file the person picked or named
        by_id = {c["id"]: c for c in kept if c.get("id") and not c.get("individual")}
        rows = [{"label": _clean_name(k["name"]), "definition": " ".join(str(k.get("about") or "").split()), "note": assist_terms.NOTE} for k in kinds]
        for c in kept:
            if c.get("individual"):
                continue                              # one particular thing is no term of the vocabulary
            parent = by_id.get(c.get("parent") or "")
            rows.append({"label": _clean_name(c["name"]), "definition": " ".join(str(c.get("definition") or "").split()), "alt": [a for a in c.get("also") or [] if a][:6],
                         "source": ", ".join(re.sub(r"\.[^./]+$", "", str(f)) for f in (c.get("files") or [])[:3]),
                         "broader": _clean_name(parent["name"]) if parent else _clean_name(c["kind"]), "note": None if c.get("origin") == "document" else assist_terms.NOTE})
        before = {t["iri"] for t in vocab.listing()["terms"]}
        added_terms = vocab.bring_in(rows, None, "").get("added", 0)
        after = vocab.listing()["terms"]
        term_of = {_key(t["label"]): t["iri"] for t in after}
        new_terms = [t["iri"] for t in after if t["iri"] not in before]
    blocks = []
    for k in kinds:
        lines = [f"{ref(kind_at[_key(_clean_name(k['name']))])} a owl:Class", f"rdfs:label {_lit(_clean_name(k['name']))}"]
        if str(k.get("about") or "").strip():
            lines.append(f"skos:definition {_lit(' '.join(str(k['about']).split()))}")
        if _key(_clean_name(k["name"])) in term_of:
            lines.append(f"prov:wasDerivedFrom <{term_of[_key(_clean_name(k['name']))]}>")
        blocks.append(" ;\n    ".join(lines) + " .")
    for c in kept:
        me = at.get(c.get("id")) or local(c["name"], "class")
        parent = at.get(c.get("parent") or "") if c.get("parent") != c.get("id") and (c.get("parent") or "") not in single else None
        if c.get("individual"):                       # one particular thing: an individual of its kind, not a class
            lines = [f"{ref(me)} a owl:NamedIndividual , {ref(parent or kind_at[_key(_clean_name(c['kind']))])}", f"rdfs:label {_lit(_clean_name(c['name']))}"]
        else:
            lines = [f"{ref(me)} a owl:Class", f"rdfs:subClassOf {ref(parent or kind_at[_key(_clean_name(c['kind']))])}", f"rdfs:label {_lit(_clean_name(c['name']))}"]
        meaning = " ".join(str(c.get("definition") or "").split())
        if meaning:
            lines.append(f"skos:definition {_lit(meaning)}")
        lines += [f"skos:altLabel {_lit(a)}" for a in (c.get("also") or [])[:6] if a]
        if c.get("origin") != "document" and meaning:
            lines.append(f"skos:editorialNote {_lit('Definition drafted by the assistant from the documents; to be checked.')}")
        files = [str(f) for f in (c.get("files") or [])[:3]]
        if files:
            lines.append(f"dcterms:source {_plain(', '.join(files))}")
        if _key(_clean_name(c["name"])) in term_of:
            lines.append(f"prov:wasDerivedFrom <{term_of[_key(_clean_name(c['name']))]}>")
        blocks.append(" ;\n    ".join(lines) + " .")
    written_relations = 0
    for r in body.get("relations") or []:
        if not isinstance(r, dict):
            continue
        a, b = kind_at.get(_key(_clean_name(r.get("from") or ""))), kind_at.get(_key(_clean_name(r.get("to") or "")))
        name = " ".join(str(r.get("name") or "").split())
        if not a or not b or not name:
            continue
        lines = [f"{ref(local(name, 'object'))} a owl:ObjectProperty", f"rdfs:label {_lit(name)}", f"rdfs:domain {ref(a)}", f"rdfs:range {ref(b)}"]
        if str(r.get("meaning") or "").strip():
            lines.append(f"skos:definition {_lit(' '.join(str(r['meaning']).split()))}")
        if str(r.get("evidence") or "").strip():
            lines.append(f"skos:example {_lit(' '.join(str(r['evidence']).split())[:400])}")
        elif str(r.get("question") or "").strip():
            lines.append(f"skos:scopeNote {_lit('Needed to answer: ' + ' '.join(str(r['question']).split())[:300])}")
        blocks.append(" ;\n    ".join(lines) + " .")
        written_relations += 1
    written_attributes = 0
    for a_ in body.get("attributes") or []:
        if not isinstance(a_, dict):
            continue
        of = kind_at.get(_key(_clean_name(a_.get("of") or "")))
        name = " ".join(str(a_.get("name") or "").split())
        if not of or not name:
            continue
        lines = [f"{ref(local(name, 'data'))} a owl:DatatypeProperty", f"rdfs:label {_lit(name)}", f"rdfs:domain {ref(of)}", f"rdfs:range {_TYPES.get(str(a_.get('type') or 'text'), 'xsd:string')}"]
        if str(a_.get("meaning") or "").strip():
            lines.append(f"skos:definition {_lit(' '.join(str(a_['meaning']).split()))}")
        if str(a_.get("question") or "").strip():
            lines.append(f"skos:scopeNote {_lit('Needed to answer: ' + ' '.join(str(a_['question']).split())[:300])}")
        blocks.append(" ;\n    ".join(lines) + " .")
        written_attributes += 1
    title = " ".join(str(body.get("title") or "").split()) or "Base ontology"
    field = " ".join(str(body.get("field") or result().get("field") or "").split())
    prefixes = {**promote._PREFIXES, "dcterms": "http://purl.org/dc/terms/"}
    head = [f"@prefix : <{ns}> ."] + [f"@prefix {p}: <{b}> ." for p, b in prefixes.items()]
    note = f"A first version, drafted by OntoDesk from documents on {now_iso()[:10]} and confirmed by a person: a base to build on." + (f" The field: {field}" if field else "")
    asked = clean_questions(body.get("questions") or [])
    scope = "".join(f" ;\n    skos:scopeNote {_lit('Should answer: ' + q)}" for q in asked)      # what the ontology was drafted to answer stays with it
    out = "\n".join(head) + f"\n\n<{ns.rstrip('#/')}> a owl:Ontology ;\n    rdfs:label {_lit(title)} ;\n    rdfs:comment {_lit(note)}{scope} .\n\n" \
        + "# ---------- the kinds of thing\n\n" + "\n\n".join(blocks[:len(kinds)]) + "\n\n# ---------- the concepts" + (" and individuals" if single else "") + "\n\n" + "\n\n".join(blocks[len(kinds):len(kinds) + len(kept)]) \
        + ("\n\n# ---------- how the kinds are connected\n\n" + "\n\n".join(blocks[len(kinds) + len(kept):len(kinds) + len(kept) + written_relations]) if written_relations else "") \
        + ("\n\n# ---------- the values things have\n\n" + "\n\n".join(blocks[len(kinds) + len(kept) + written_relations:]) if written_attributes else "") + "\n"
    try:
        Graph().parse(data=out, format="turtle")      # what is written must read back; otherwise nothing is written
    except Exception as err:
        raise ApiError(500, "write_failed", f"The result would not be valid Turtle, so nothing was written: {str(err).splitlines()[0][:200]}") from err
    if dry:
        return {"file": path.name, "turtle": out, "namespace": ns, "kinds": len(kinds), "concepts": len(kept) - len(single), "individuals": len(single), "relations": written_relations, "attributes": written_attributes}
    wsmod.atomic_write(path, out.encode("utf-8"))
    _note_written(Path(root), path, new_terms)
    fid = next((i.id for i in store.WORKSPACE.files(max_age=0).values() if i.path == path), None)
    # the draft has done its work: what it made is in the file (and the vocabulary) now; its questions live on with the file
    try:
        from ontodesk.core import questions as cq
        cq.adopt(asked, path.relative_to(root).as_posix())
    except Exception:                                 # noqa: BLE001  (the file is written; taking the questions over must not undo that)
        pass
    discard()
    from ontodesk.core import places
    return {"file": path.name, "where": places.shown(path), "id": fid, "kinds": len(kinds), "concepts": len(kept) - len(single), "individuals": len(single), "relations": written_relations, "attributes": written_attributes, "terms": added_terms, "namespace": ns,
            "questions": len(asked)}


# ---------------------------------------------------------------- clearing what a draft made

_MARK = "drafted by OntoDesk from documents"          # stands in the header of every file a draft wrote


def _written_path(root: Path) -> Path:
    return root / wsmod.VERSIONS_DIR / "draft-written.json"


def _written(root: Path) -> list[dict]:
    try:
        got = json.loads(_written_path(root).read_text(encoding="utf-8"))
        return [w for w in got if isinstance(w, dict) and isinstance(w.get("file"), str)] if isinstance(got, list) else []
    except (OSError, ValueError):
        return []


def _note_written(root: Path, path: Path, terms: list[str]) -> None:
    """Remember which file a draft wrote and which terms it added, so that both can be cleared again."""
    try:
        rel = path.relative_to(root).as_posix()
        rows = [w for w in _written(root) if w["file"] != rel] + [{"file": rel, "terms": terms, "at": now_iso()}]
        _written_path(root).parent.mkdir(parents=True, exist_ok=True)
        wsmod.atomic_write(_written_path(root), json.dumps(rows, ensure_ascii=False).encode("utf-8"))
    except (OSError, ValueError):
        pass                                          # without the note the file is still known by its header


def made() -> dict:
    """What a draft has left in the workspace: the draft itself, the ontology files written from it, and the terms it
    added to the vocabulary (with them, their places in the taxonomy)."""
    root = Path(store.WORKSPACE.root)
    noted = {w["file"]: w for w in _written(root)}
    have = {t["iri"]: t for t in vocab.listing()["terms"]}
    files, terms = [], set()
    for info in store.WORKSPACE.files(max_age=0).values():
        try:
            rel = Path(info.path).relative_to(root).as_posix()
            text = Path(info.path).read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue
        if _MARK not in text[:6000]:
            continue                                  # not (or no longer) a file a draft wrote
        files.append({"id": info.id, "name": info.name})
        if rel in noted:
            terms.update(i for i in noted[rel].get("terms") or [] if i in have)
        else:                                         # written before notes were kept: the terms its classes come from, while nobody has reviewed them
            terms.update(i for i in re.findall(r"prov:wasDerivedFrom <([^>]+)>", text) if i in have and have[i].get("status") == "draft")
    for w in noted.values():                          # a file that was deleted by hand: its terms are still the draft's
        terms.update(i for i in w.get("terms") or [] if i in have)
    st = _load(root)
    return {"draft": st.get("status") not in (None, "none"), "concepts": len(result().get("concepts") or []), "files": files, "terms": sorted(terms)}


def clear_terms(iris: list[str]) -> dict:
    """Take the draft's terms out of the vocabulary (and so out of the taxonomy); a copy of the vocabulary goes to the trash first."""
    if not iris:
        return {"removed": 0, "kept": None}
    root = Path(store.WORKSPACE.root)
    kept = None
    try:
        trash = root / wsmod.VERSIONS_DIR / "trash"
        trash.mkdir(parents=True, exist_ok=True)
        kept = trash / f"vocabulary-{time.strftime('%Y%m%d-%H%M%S')}.ttl"
        kept.write_bytes(vocab._path().read_bytes())
    except OSError:
        kept = None
    gone = vocab.remove(iris)
    return {"removed": gone.get("removed", 0), "kept": kept.relative_to(root).as_posix() if kept else None}


def forget_written() -> None:
    try:
        _written_path(Path(store.WORKSPACE.root)).unlink(missing_ok=True)
    except OSError:
        pass


# ---------------------------------------------------------------- going through a vocabulary that is there already

_clean_job: dict = {"thread": None, "root": None}


def _cleanup_path(root: Path) -> Path:
    return _dir(root) / "cleanup.json"


def _cu_load(root: Path) -> dict:
    try:
        return json.loads(_cleanup_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "none", "rows": []}


def _cu_update(root: Path, **changes) -> dict:
    with _lock:
        st = _cu_load(root)
        st.update(changes)
        _dir(root).mkdir(parents=True, exist_ok=True)
        wsmod.atomic_write(_cleanup_path(root), json.dumps(st, ensure_ascii=False).encode("utf-8"))
        return st


def cleanup_state() -> dict:
    if store.WORKSPACE.root is None:
        return {"status": "none", "rows": [], "running": False}
    root = Path(store.WORKSPACE.root)
    t = _clean_job["thread"]
    live = bool(t and t.is_alive() and _clean_job["root"] == str(root))
    st = _cu_load(root)
    if not live and st.get("status") == "running":
        st["status"] = "interrupted"
    have = {t["iri"] for t in vocab.listing()["terms"]} if st.get("rows") else set()
    st["rows"] = [r for r in st.get("rows") or [] if r["iri"] in have]      # what was removed since is no longer listed
    return {**st, "running": live}


def _cleanup_question(field: str, kinds: list[dict], terms: list[dict]) -> str:
    return (f"The field: {field}\n\nKinds of thing in this field:\n" + "\n".join(f"- {k['name']}: {k['about']}" for k in kinds) + "\n\n"
            "Terms of a vocabulary that was collected from documents, some with a definition:\n"
            + "\n".join(f"{i + 1}. {t['label']}" + (f" [{t['definition'][:160]}]" if t["definition"] else "") for i, t in enumerate(terms)) + "\n\n"
            "For each term decide whether it names a CONCEPT of this field: a thing, a sort of thing, a part, a material, a step, a fault, a property, a measure, a role or the like, "
            "which people of the field would define and say things about.\n" + _NOT_A_CONCEPT +
            'Give "concept" (true or false), "kind" (one of the kinds above exactly as written, or "" when none fits), and for a term that is no concept "why" in at most six words.\n'
            'Answer as {"terms": [{"n": 1, "concept": true, "kind": "...", "why": ""}]}, one entry for every term.')


def cleanup_start(field: str) -> dict:
    """Let the model go through the vocabulary and say which terms are concepts of the field and which are only wording."""
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "The vocabulary needs a workspace.")
    root = Path(store.WORKSPACE.root)
    s = assistant.settings()
    if s["mode"] == "off" or not s["model"]:
        raise ApiError(409, "llm_off", "This needs the assistant: it is the model that tells a concept from mere wording. Switch it on under Assistant and choose a model.")
    field = " ".join((field or "").split())[:1200]
    if len(field) < 8:
        raise ApiError(422, "bad_request", "Say in a sentence or two what the vocabulary is about.")
    t = _clean_job["thread"]
    if t and t.is_alive():
        raise ApiError(409, "busy", "The vocabulary is being gone through already.")
    terms = vocab.listing()["terms"]
    if not terms:
        raise ApiError(422, "empty", "There are no terms to go through.")
    _cu_update(root, status="running", percent=0, field=field, rows=[], kinds=[], error=None, trouble=None, model=s["model"], total=len(terms), started=now_iso(),
               questions=0, questionsDone=0, waitingSince=None)
    _job["stop"] = False

    def work() -> None:
        try:
            ask = _Asker(lambda **changes: _cu_update(root, **changes))
            order = sorted(terms, key=lambda t: t["label"].lower())
            got = ask.one(_kinds_question(field, [t["label"] for t in order[:160]]), 900, essential=True)
            kinds, seen = [], set()
            for k in (got or {}).get("kinds") or []:
                name = _clean_name(k.get("name") if isinstance(k, dict) else "")
                if name and not _NOT_A_KIND.match(name) and _key(name) not in seen:
                    seen.add(_key(name))
                    kinds.append({"name": name, "about": " ".join(str(k.get("about") or "").split())[:240]})
            if len(kinds) < 2:
                raise ApiError(502, "llm_answer", "The model did not name the kinds of thing the field is about. Another model may do better: under Assistant, press Find a model that works.")
            _cu_update(root, kinds=kinds, percent=5)
            groups = [order[i:i + 30] for i in range(0, len(order), 30)]
            answers = ask.many([(_cleanup_question(field, kinds, g), 45 * len(g) + 300) for g in groups],
                               after=lambda done, total: _cu_update(root, percent=5 + int(95 * done / max(1, total))))
            by_kind = {_key(k["name"]): k["name"] for k in kinds}
            rows = []
            for group, got in zip(groups, answers):
                said = {r["n"]: r for r in (got or {}).get("terms") or [] if isinstance(r, dict) and isinstance(r.get("n"), int)}
                for i, t in enumerate(group):
                    r = said.get(i + 1)
                    rows.append({"iri": t["iri"], "label": t["label"], "definition": t["definition"], "status": t["status"],
                                 "concept": None if r is None else bool(r.get("concept")), "kind": by_kind.get(_key(str((r or {}).get("kind") or ""))) or "",
                                 "why": " ".join(str((r or {}).get("why") or "").split())[:80]})
            _cu_update(root, status="stopped" if _job["stop"] else "done", percent=100, rows=rows, finished=now_iso(), waitingSince=None)
        except ApiError as err:
            _cu_update(root, status="failed", error=err.detail, waitingSince=None)
        except Exception as err:                     # noqa: BLE001
            _cu_update(root, status="failed", error=str(err).splitlines()[0][:300] if str(err) else type(err).__name__, waitingSince=None)
    th = threading.Thread(target=work, daemon=True, name="ontodesk-cleanup")
    _clean_job.update({"thread": th, "root": str(root)})
    th.start()
    return cleanup_state()
