"""A first ontology drafted from documents: kinds, concepts with their meaning, a tree, relations, and what is written."""

import io
import json
import re
import time
import zipfile

import pytest
from fastapi.testclient import TestClient
from rdflib import OWL, RDF, RDFS, Graph, Namespace
from rdflib.namespace import SKOS

from ontodesk.core import assistant, draft, store
from ontodesk.main import app, start_up

H = {"X-OntoDesk": "1"}
FIELD = "Faults of bookbinding in a library: the faults, their causes, the materials and the checks."
DOCS = {
    "reports/binding report.md": "# Binding report\n\nA spine break is a fault where the spine of a volume splits. Thin spine glue causes a spine break.\n"
                                 "The spine glue is spread by the glue roller. A page lift is a fault where pages come loose. Thin spine glue causes a page lift too.\n"
                                 "The pull test measures how firmly a page holds. Each spine break is noted with its volume.\n",
    "mails/question.md": "**From:** Ada Reader <ada@example.org>\n**Sent:** Monday\n**Subject:** Spine break on returned volumes\n\nHi Tom,\n\n"
                         "the spine break came back on ten volumes. The spine glue was thin again, and the pull test failed on six.\nSee the next page of the report.\n\nBest regards,\nAda Reader\n",
}


def zipped() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in DOCS.items():
            z.writestr(name, text)
    return out.getvalue()


def model(system, user, max_tokens=1200, model=None, timeout=600):
    """A stand-in: it knows the bookbinding field and answers in the form asked for."""
    if "Name the 5 to 9 kinds" in user:
        return {"kinds": [{"name": "Fault", "about": "Something that is wrong with a bound volume."}, {"name": "Material", "about": "What a volume is bound with."},
                          {"name": "Check", "about": "A way to measure the binding."}, {"name": "Other", "about": "The rest."}]}
    if "which OTHER concept" in user:
        rows = re.findall(r"^(\d+)\. ([^:]+):", user, re.M)
        at = {name.strip().lower(): int(n) for n, name in rows}
        return {"under": [{"n": int(n), "of": at.get("spine break", 0) if name.strip().lower() == "page lift" and False else 0} for n, name in rows]}
    if "relations between the kinds" in user:
        n = next((int(i) for i, s in re.findall(r"^(\d+)\. (.+)$", user.split("Sentences from the documents:")[1], re.M) if "causes" in s), 1)
        return {"relations": [{"name": "has cause", "from": "Fault", "to": "Material", "meaning": "A fault comes from the state of a material.", "sentence": n},
                              {"name": "made up", "from": "Fault", "to": "Nowhere", "meaning": "No such kind.", "sentence": 1}]}
    known = {"spine break": ("Fault", "a fault where the spine of a volume splits", True), "page lift": ("Fault", "a fault where pages come loose", True),
             "spine glue": ("Material", "The glue that holds the spine of a volume together.", False), "pull test": ("Check", "A test that measures how firmly a page holds.", False),
             "glue roller": ("Material", "", False)}
    out = []
    for n, name in re.findall(r"^(\d+)\. (.+?)(?: \[| ::)", user.split("each with sentences it stands in:")[1], re.M):
        k = known.get(name.strip().lower())
        out.append({"n": int(n), "concept": bool(k), "kind": k[0] if k else "", "name": name.strip(), "definition": k[1] if k else "", "quoted": bool(k and k[2])})
    return {"terms": out}


@pytest.fixture
def client(tmp_path, monkeypatch):
    start_up(tmp_path / "bindery", state_dir=str(tmp_path / "state"))
    monkeypatch.setattr(assistant, "chat", model)
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "gateway", "url": "http://x", "model": "stand-in", "key": "", "auth": "bearer", "keyFrom": None})
    yield TestClient(app)
    draft.stop()
    draft.wait(20)


def run(client):
    r = client.post("/api/draft", files=[("files", ("bindery.zip", zipped(), "application/zip"))], data={"field": FIELD}, headers=H)
    assert r.status_code == 202, r.text
    draft.wait(60)
    return client.get("/api/draft").json()


def test_a_draft_names_kinds_concepts_with_meaning_and_relations(client):
    st = run(client)
    assert st["status"] == "done" and st["error"] is None and [f["name"] for f in st["files"]] == ["reports/binding report.md", "mails/question.md"]
    got = client.get("/api/draft/result").json()
    assert [k["name"] for k in got["kinds"]] == ["Fault", "Material", "Check"]                       # "Other" is no kind
    by = {c["name"].lower(): c for c in got["concepts"]}
    assert set(by) == {"spine break", "page lift", "spine glue", "pull test"}                         # wording, names and what has no meaning are left out
    assert by["spine break"]["kind"] == "Fault" and by["spine break"]["origin"] == "document" and "spine of a volume splits" in by["spine break"]["definition"]
    assert by["spine glue"]["origin"] == "assistant" and by["spine glue"]["evidence"] and by["spine glue"]["files"]
    assert not any(w in by for w in ("glue roller", "next page", "ada", "volume", "report"))
    rel = got["relations"]
    assert [(r["name"], r["from"], r["to"]) for r in rel] == [("has cause", "Fault", "Material")] and "causes" in rel[0]["evidence"]      # a relation needs kinds that exist and a sentence shown


def test_what_is_confirmed_is_written_as_an_ontology_and_as_terms(client):
    run(client)
    got = client.get("/api/draft/result").json()
    concepts = got["concepts"]
    lift = next(c for c in concepts if c["name"].lower() == "page lift")
    brk = next(c for c in concepts if c["name"].lower() == "spine break")
    lift["parent"] = brk["id"]                                                                        # the person puts one under the other
    r = client.post("/api/draft/write", json={"file": "bindery.ttl", "namespace": "https://example.org/bindery#", "title": "Bindery", "kinds": got["kinds"],
                                              "concepts": [c for c in concepts if c["name"].lower() != "pull test"], "relations": got["relations"], "vocabulary": True}, headers=H)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["file"] == "bindery.ttl" and out["kinds"] == 3 and out["concepts"] == 3 and out["relations"] == 1 and out["terms"] == 6
    g = Graph().parse(store.WORKSPACE.root / "bindery.ttl", format="turtle")
    B = Namespace("https://example.org/bindery#")
    assert (B.SpineBreak, RDF.type, OWL.Class) in g and (B.SpineBreak, RDFS.subClassOf, B.Fault) in g and (B.PageLift, RDFS.subClassOf, B.SpineBreak) in g
    assert (B.SpineGlue, RDFS.subClassOf, B.Material) in g and (B.PullTest, RDF.type, OWL.Class) not in g and (B.Check, RDF.type, OWL.Class) in g
    assert (B.hasCause, RDF.type, OWL.ObjectProperty) in g and (B.hasCause, RDFS.domain, B.Fault) in g and (B.hasCause, RDFS.range, B.Material) in g
    assert "spine of a volume splits" in str(g.value(B.SpineBreak, SKOS.definition)) and "drafted by the assistant" in str(g.value(B.SpineGlue, SKOS.editorialNote))
    assert g.value(B.SpineBreak, SKOS.editorialNote) is None                                           # its meaning is the document's own
    terms = {t["label"]: t for t in client.get("/api/vocab").json()["terms"]}
    assert {"Fault", "Material", "Check", "Spine break", "Page lift", "Spine glue"} == set(terms)
    assert client.get("/api/taxonomy").json()["placed"] == 5                                           # the tree is there as well (a kind with nothing under it stands alone)
    assert client.post("/api/draft/write", json={"file": "bindery.ttl", "kinds": got["kinds"], "concepts": concepts}, headers=H).status_code == 409      # a file is never written over


def test_without_a_model_nothing_starts(client, monkeypatch):
    files = [("files", ("a.md", b"A spine break is a fault.", "text/markdown"))]
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "off", "url": "", "model": "", "key": "", "auth": "bearer", "keyFrom": None})
    r = client.post("/api/draft", files=files, data={"field": FIELD}, headers=H)
    assert r.status_code == 409 and "assistant" in r.json()["detail"]


def test_a_model_that_answers_nothing_usable_ends_with_a_plain_word(client, monkeypatch):
    monkeypatch.setattr(assistant, "chat", lambda *a, **k: {"text": "I cannot help with that."})
    st = run(client)
    assert st["status"] == "failed" and "Another model" in st["error"]


def test_a_vocabulary_that_is_there_is_gone_through(client):
    for label, meaning in (("Spine break", "A fault where the spine splits."), ("Small text", ""), ("Spine glue", ""), ("Ada Reader", "")):
        client.post("/api/vocab/terms", json={"label": label, "definition": meaning}, headers=H)

    def judge(system, user, max_tokens=1200, model=None, timeout=600):
        if "Name the 5 to 9 kinds" in user:
            return {"kinds": [{"name": "Fault", "about": "Something wrong."}, {"name": "Material", "about": "What is used."}]}
        rows = re.findall(r"^(\d+)\. (.+?)(?: \[|$)", user.split("some with a definition:")[1].split("For each term")[0], re.M)
        good = {"spine break": "Fault", "spine glue": "Material"}
        return {"terms": [{"n": int(n), "concept": name.strip().lower() in good, "kind": good.get(name.strip().lower(), ""), "why": "" if name.strip().lower() in good else "ordinary wording"} for n, name in rows]}
    assistant.chat = judge
    assert client.post("/api/draft/cleanup", json={"field": FIELD}, headers=H).status_code == 202
    for _ in range(200):
        st = client.get("/api/draft/cleanup").json()
        if not st["running"]:
            break
        time.sleep(0.05)
    assert st["status"] == "done", json.dumps(st)[:300]
    rows = {r["label"]: r for r in st["rows"]}
    assert rows["Spine break"]["concept"] is True and rows["Spine break"]["kind"] == "Fault" and rows["Small text"]["concept"] is False and rows["Small text"]["why"] == "ordinary wording"
    assert rows["Ada Reader"]["concept"] is False and rows["Spine glue"]["kind"] == "Material"
    gone = [r["iri"] for r in st["rows"] if r["concept"] is False]
    client.post("/api/vocab/remove", json={"iris": gone}, headers=H)
    assert {r["label"] for r in client.get("/api/draft/cleanup").json()["rows"]} == {"Spine break", "Spine glue"}      # what was removed is no longer listed


def test_what_rules_can_tell_is_no_concept_is_sifted_out():
    def c(name, origin="assistant", count=4, alone=4):
        return {"id": name, "name": name, "kind": "Fault", "definition": "x y z", "origin": origin, "parent": None, "count": count, "alone": alone, "lang": "en"}
    rows = [c("Spine break"), c("Fault"), c("Faults"), c("N/mm"), c("Millimetre"), c("Glue causes page lift"), c("Glue film thickness"),
            c("Thickness", count=5, alone=0), c("Adhesive", count=6, alone=4), c("Hot-melt adhesive"), c("Film thickness", origin="document", count=1, alone=0)]
    kept = {v["name"] for v in draft._sift({draft._key(r["name"]): r for r in rows}, [{"name": "Fault", "about": ""}]).values()}
    assert kept == {"Spine break", "Glue film thickness", "Adhesive", "Hot-melt adhesive", "Film thickness"}
    # a kind's own name, units, a statement, and a piece that never stands by itself are out; a general word that is used by itself stays, and so does what a document defines


stand_in = model


QUESTIONS = ["Which fault does thin spine glue cause?", "Which check measures how firmly a page holds?", "Which supplier delivered the spine glue?"]


def with_questions(system, user, max_tokens=1200, model=None, timeout=600):
    """The stand-in of above, which also reads the questions."""
    if "Split each into its simple parts" in user:
        return {"questions": []}                                                          # this model splits nothing: every question is its own one part
    if "It must be able to answer these simple questions" in user:
        return {"relations": []}
    if "Questions it should be able to answer:" in user:
        return {"questions": [{"n": 1, "covered": True, "how": "Fault --has cause--> Material", "missing": ""}, {"n": 2, "covered": True, "how": "Check --measures--> Fault", "missing": ""},
                              {"n": 3, "covered": False, "how": "", "missing": "no concept for supplier"}]}
    if "relations between the kinds" in user:
        assert "Q1. Which fault does thin spine glue cause?" in user and '"question"' in user
        n = next((int(i) for i, s in re.findall(r"^(\d+)\. (.+)$", user.split("Sentences from the documents:")[1], re.M) if "causes" in s), 1)
        return {"relations": [{"name": "has cause", "from": "Fault", "to": "Material", "meaning": "A fault comes from a material.", "sentence": n, "question": 0},
                              {"name": "measures", "from": "Check", "to": "Fault", "meaning": "A check measures a fault.", "sentence": 0, "question": 2},
                              {"name": "floats", "from": "Check", "to": "Fault", "meaning": "Rests on nothing.", "sentence": 0, "question": 0}]}
    if "which OTHER concept" not in user:
        assert "Questions the ontology must be able to answer:" in user                  # the kinds and the concepts are chosen with the questions in view
    return stand_in(system, user)


def test_questions_the_ontology_should_answer_guide_the_draft_and_are_checked(client, monkeypatch):
    monkeypatch.setattr(assistant, "chat", with_questions)
    r = client.post("/api/draft", files=[("files", ("bindery.zip", zipped(), "application/zip"))], data={"field": FIELD, "questions": "\n".join(f"{i + 1}. {q}" for i, q in enumerate(QUESTIONS))}, headers=H)
    assert r.status_code == 202, r.text
    draft.wait(60)
    assert client.get("/api/draft").json()["status"] == "done", client.get("/api/draft").json().get("error")
    got = client.get("/api/draft/result").json()
    assert got["questions"] == QUESTIONS                                                  # the numbering is taken off
    rel = {x["name"]: x for x in got["relations"]}
    assert set(rel) == {"has cause", "measures"} and rel["measures"]["question"] == QUESTIONS[1] and rel["measures"]["evidence"] == "" and rel["has cause"]["evidence"]
    assert [(c["covered"], c["missing"]) for c in got["coverage"]] == [(True, ""), (True, ""), (False, "no concept for supplier")]
    out = client.post("/api/draft/write", json={"file": "asked.ttl", "namespace": "https://example.org/asked#", "kinds": got["kinds"], "concepts": got["concepts"], "relations": got["relations"],
                                                "questions": got["questions"], "vocabulary": False}, headers=H)
    assert out.status_code == 201 and out.json()["questions"] == 3
    g = Graph().parse(store.WORKSPACE.root / "asked.ttl", format="turtle")
    A = Namespace("https://example.org/asked#")
    notes = {str(o) for o in g.objects(next(g.subjects(RDF.type, OWL.Ontology)), SKOS.scopeNote)}
    assert notes == {"Should answer: " + q for q in QUESTIONS}
    assert "Needed to answer: " + QUESTIONS[1] == str(g.value(A.measures, SKOS.scopeNote)) and g.value(A.hasCause, SKOS.example) is not None
    # the draft is done with: it is cleared, and its questions go on at the Competency page as the questions of the written file
    assert client.get("/api/draft").json()["status"] == "none"
    kept = client.get("/api/questions").json()
    assert kept["files"]["asked.ttl"]["questions"] == QUESTIONS


def test_questions_are_read_from_a_sheet_a_table_or_text(client):
    pytest.importorskip("openpyxl")
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet.append(["No", "Competency question", "Priority"])
    for i, q in enumerate(QUESTIONS):
        sheet.append([i + 1, q, "high"])
    raw = io.BytesIO()
    book.save(raw)
    ask = lambda name, data: client.post("/api/draft/questions", files={"file": (name, data, "application/octet-stream")}, headers=H).json()["questions"]      # noqa: E731
    assert ask("questions.xlsx", raw.getvalue()) == QUESTIONS                             # the column that says it holds the questions
    assert ask("questions.csv", ("id;text\n" + "\n".join(f"{i};{q}" for i, q in enumerate(QUESTIONS))).encode()) == QUESTIONS      # no telling heading: the column with the questions
    assert ask("questions.txt", ("CQ1: " + QUESTIONS[0] + "\n- " + QUESTIONS[1] + "\n\n" + QUESTIONS[1] + "\nshort\n").encode()) == QUESTIONS[:2]      # numbering off, each once, nothing too short


def test_without_a_word_on_the_field_the_model_says_what_the_documents_are_about(client, monkeypatch):
    seen = []

    def guess(system, user, max_tokens=1200, model=None, timeout=600):
        if "what field these documents are about" in user:
            assert "binding report.md" in user and "spine break" in user.lower()
            return {"field": "Faults of bookbinding, their causes and the checks."}
        seen.append(user)
        return stand_in(system, user)
    monkeypatch.setattr(assistant, "chat", guess)
    r = client.post("/api/draft", files=[("files", ("bindery.zip", zipped(), "application/zip"))], data={"field": ""}, headers=H)
    assert r.status_code == 202, r.text
    draft.wait(60)
    st = client.get("/api/draft").json()
    assert st["status"] == "done" and st["field"] == "Faults of bookbinding, their causes and the checks." and st["fieldGuessed"] is True
    got = client.get("/api/draft/result").json()
    assert got["fieldGuessed"] is True and got["field"].startswith("Faults of bookbinding") and len(got["concepts"]) == 4
    assert all("The field: Faults of bookbinding, their causes and the checks." in u for u in seen if "The field:" in u)      # the rest of the work uses what the model said


COMPOUND = ["Which fault does thin spine glue cause, and which supplier delivered that glue?"]


def splitting(system, user, max_tokens=1200, model=None, timeout=600):
    """A stand-in that splits a question which asks two things, and gives each part what it needs."""
    if "Split each into its simple parts" in user:
        return {"questions": [{"n": 1, "parts": ["Which fault does thin spine glue cause?", "Which supplier delivered the spine glue?"]}]}
    if "Name the 5 to 9 kinds" in user:
        assert "(in parts: Which fault does thin spine glue cause? / Which supplier delivered the spine glue?)" in user and '"asked": true' in user
        return {"kinds": [*stand_in(system, user)["kinds"], {"name": "Supplier", "about": "Who delivers a material.", "asked": True}]}
    if "It must be able to answer these simple questions" in user:
        assert "P2. Which supplier delivered the spine glue?" in user and "- Supplier: (none yet)" in user
        return {"relations": [{"name": "delivered by", "from": "Material", "to": "Supplier", "meaning": "Who delivered a material.", "part": 2},
                              {"name": "nowhere to", "from": "Material", "to": "Vendor", "meaning": "No such kind.", "part": 2}]}
    if "Questions it should be able to answer:" in user:
        full = "delivered by" in user
        return {"questions": [{"n": 1, "covered": True, "how": "Fault --has cause--> Material", "missing": ""},
                              {"n": 2, "covered": full, "how": "Material --delivered by--> Supplier" if full else "", "missing": "" if full else "no relation to Supplier"}]}
    return stand_in(system, user)


def test_a_question_that_asks_two_things_is_split_and_each_part_gets_its_kind_and_relation(client, monkeypatch):
    monkeypatch.setattr(assistant, "chat", splitting)
    r = client.post("/api/draft", files=[("files", ("bindery.zip", zipped(), "application/zip"))], data={"field": FIELD, "questions": COMPOUND[0]}, headers=H)
    assert r.status_code == 202, r.text
    draft.wait(60)
    assert client.get("/api/draft").json()["status"] == "done", client.get("/api/draft").json().get("error")
    got = client.get("/api/draft/result").json()
    assert got["questions"] == COMPOUND and got["parts"] == [["Which fault does thin spine glue cause?", "Which supplier delivered the spine glue?"]]
    kinds = {k["name"]: k for k in got["kinds"]}
    assert kinds["Supplier"].get("asked") is True and not [c for c in got["concepts"] if c["kind"] == "Supplier"]     # a kind the question needs stays, though the documents name nothing for it
    rel = {x["name"]: x for x in got["relations"]}
    assert set(rel) == {"has cause", "delivered by"} and rel["delivered by"]["question"] == COMPOUND[0] and rel["delivered by"]["to"] == "Supplier"
    cov = got["coverage"]
    assert len(cov) == 1 and cov[0]["covered"] is True and [p["covered"] for p in cov[0]["parts"]] == [True, True]
    # after the person took the relation out, the same check says which part is open
    body = {"kinds": [{"name": k["name"], "concepts": [c["name"] for c in got["concepts"] if c["kind"] == k["name"]]} for k in got["kinds"]],
            "relations": [{"name": "has cause", "from": "Fault", "to": "Material"}]}
    again = client.post("/api/draft/coverage", json=body, headers=H)
    assert again.status_code == 200, again.text
    c = again.json()["coverage"][0]
    assert c["covered"] is False and [p["covered"] for p in c["parts"]] == [True, False] and c["missing"] == "no relation to Supplier"


def test_clearing_takes_the_draft_its_file_and_its_terms_and_leaves_what_was_there_before(client):
    r = client.post("/api/vocab/terms", json={"label": "Own term", "definition": "A term the person wrote before any draft."}, headers=H)
    assert r.status_code in (200, 201), r.text
    run(client)
    got = client.get("/api/draft/result").json()
    out = client.post("/api/draft/write", json={"file": "base.ttl", "namespace": "https://example.org/base#", "kinds": got["kinds"], "concepts": got["concepts"], "relations": got["relations"],
                                                "vocabulary": True}, headers=H)
    assert out.status_code == 201 and out.json()["terms"] == 7                            # three kinds and four concepts
    made = client.get("/api/draft/made").json()
    assert made["draft"] is False and [f["name"] for f in made["files"]] == ["base.ttl"] and len(made["terms"]) == 7      # once written, the draft itself is gone
    done = client.post("/api/draft/clear", json={"files": True, "terms": True}, headers=H)
    assert done.status_code == 200, done.text
    assert done.json()["files"] == ["base.ttl"] and done.json()["terms"] == 7 and not done.json()["problems"]
    assert not (store.WORKSPACE.root / "base.ttl").exists() and list((store.WORKSPACE.root / ".ontodesk" / "trash").glob("*base.ttl"))      # the file is in the trash, not gone
    assert [t["label"] for t in client.get("/api/vocab").json()["terms"]] == ["Own term"]            # what the person had stays
    assert client.get("/api/draft").json()["status"] == "none"
    assert client.get("/api/draft/made").json() == {"draft": False, "concepts": 0, "files": [], "terms": []}
    # and a new draft writes a file of the same name again
    run(client)
    got = client.get("/api/draft/result").json()
    again = client.post("/api/draft/write", json={"file": "base.ttl", "namespace": "https://example.org/base#", "kinds": got["kinds"], "concepts": got["concepts"], "vocabulary": False}, headers=H)
    assert again.status_code == 201, again.text


def test_a_number_or_code_is_one_thing_and_is_written_as_an_individual_and_the_file_can_be_seen_first(client):
    assert draft._one_thing("LB240117.03") and draft._one_thing("310455/310455") and draft._one_thing("B-2024-117")
    assert not draft._one_thing("Spine break") and not draft._one_thing("ISO 9001") and not draft._one_thing("PVA adhesive") and not draft._one_thing("2-ply sample")
    run(client)
    got = client.get("/api/draft/result").json()
    assert all(c["individual"] is False for c in got["concepts"])
    fault = next(c for c in got["concepts"] if c["name"].lower() == "spine break")
    body = {"file": "seen.ttl", "namespace": "https://example.org/seen#", "kinds": got["kinds"], "relations": got["relations"], "vocabulary": True,
            "concepts": [*got["concepts"], {"id": "x1", "name": "Case 4711", "kind": "Fault", "definition": "The spine break noted on ten volumes in March.", "origin": "assistant", "parent": fault["id"], "individual": True}]}
    seen = client.post("/api/draft/preview", json=body, headers=H)
    assert seen.status_code == 200 and seen.json()["individuals"] == 1 and seen.json()["concepts"] == 4
    assert ":Case4711 a owl:NamedIndividual , :SpineBreak" in seen.json()["turtle"] and ":SpineBreak a owl:Class" in seen.json()["turtle"]
    assert not (store.WORKSPACE.root / "seen.ttl").exists() and client.get("/api/draft").json()["status"] == "done"      # looking changes nothing
    assert client.get("/api/vocab").json()["terms"] == []
    out = client.post("/api/draft/write", json=body, headers=H)
    assert out.status_code == 201 and out.json()["individuals"] == 1 and out.json()["terms"] == 7                      # the individual is no term
    g = Graph().parse(store.WORKSPACE.root / "seen.ttl", format="turtle")
    S = Namespace("https://example.org/seen#")
    assert (S.Case4711, RDF.type, OWL.NamedIndividual) in g and (S.Case4711, RDF.type, S.SpineBreak) in g and (S.Case4711, RDF.type, OWL.Class) not in g


def test_open_questions_get_proposals_for_kinds_relations_and_attributes_which_are_written_when_kept(client, monkeypatch):
    run(client)
    got = client.get("/api/draft/result").json()
    seen = []

    def proposing(system, user, max_tokens=1200, model=None, timeout=600):
        seen.append(user)
        assert "G1. Who noted a fault? [missing: no concept for person]" in user and "- Fault --has cause--> Material" in user
        return {"kinds": [{"name": "Person", "about": "Someone who takes part in the work.", "gap": 1}, {"name": "Unused", "about": "Nothing points here.", "gap": 1}, {"name": "Fault", "about": "There already.", "gap": 1}],
                "relations": [{"name": "noted by", "from": "Fault", "to": "Person", "meaning": "Who noted a fault.", "gap": 1}, {"name": "is related to", "from": "Fault", "to": "Person", "meaning": "Vague.", "gap": 1},
                              {"name": "goes nowhere", "from": "Fault", "to": "Vendor", "meaning": "No such kind.", "gap": 1}],
                "attributes": [{"name": "noted on", "of": "Fault", "type": "date", "meaning": "The day a fault was noted.", "gap": 2}, {"name": "weight", "of": "Nothing", "type": "number", "meaning": "No such kind.", "gap": 2}]}
    monkeypatch.setattr(assistant, "chat", proposing)
    body = {"kinds": [{"name": k["name"], "about": k["about"], "concepts": [c["name"] for c in got["concepts"] if c["kind"] == k["name"]]} for k in got["kinds"]],
            "relations": [{"name": "has cause", "from": "Fault", "to": "Material"}],
            "gaps": [{"text": "Who noted a fault?", "missing": "no concept for person", "question": "Who noted a fault, and when?"}, {"text": "When was a fault noted?", "missing": "no date"}]}
    r = client.post("/api/draft/gaps", json=body, headers=H)
    assert r.status_code == 200, r.text
    out = r.json()
    assert [k["name"] for k in out["kinds"]] == ["Person"] and out["kinds"][0]["question"] == "Who noted a fault, and when?"       # only a new kind that something uses
    assert [(x["name"], x["from"], x["to"], x["question"]) for x in out["relations"]] == [("noted by", "Fault", "Person", "Who noted a fault, and when?")]
    assert [(a["name"], a["of"], a["type"], a["question"]) for a in out["attributes"]] == [("noted on", "Fault", "date", "When was a fault noted?")]
    assert client.get("/api/draft/result").json()["relations"] == got["relations"]                                              # proposals only: the draft is as it was
    monkeypatch.setattr(assistant, "chat", stand_in)
    done = client.post("/api/draft/write", json={"file": "gaps.ttl", "namespace": "https://example.org/gaps#", "kinds": [*got["kinds"], *out["kinds"]], "concepts": got["concepts"],
                                                 "relations": [*got["relations"], *out["relations"]], "attributes": out["attributes"], "vocabulary": False}, headers=H)
    assert done.status_code == 201 and done.json()["attributes"] == 1, done.text
    g = Graph().parse(store.WORKSPACE.root / "gaps.ttl", format="turtle")
    G = Namespace("https://example.org/gaps#")
    XSD = Namespace("http://www.w3.org/2001/XMLSchema#")
    assert (G.notedOn, RDF.type, OWL.DatatypeProperty) in g and g.value(G.notedOn, RDFS.domain) == G.Fault and g.value(G.notedOn, RDFS.range) == XSD.date
    assert (G.Person, RDF.type, OWL.Class) in g and g.value(G.notedBy, RDFS.range) == G.Person
    assert str(g.value(G.notedOn, SKOS.scopeNote)) == "Needed to answer: When was a fault noted?"


def test_a_model_that_is_too_slow_for_one_request_does_not_end_the_draft(client, monkeypatch):
    from ontodesk.core.store import ApiError
    late = ApiError(504, "llm_slow", "The model took too long to answer.")
    sizes = []

    def slow_on_big(system, user, max_tokens=1200, model_=None, timeout=600):
        if "each with sentences it stands in:" in user:
            n = len(re.findall(r"^(\d+)\. (.+?)(?: \[| ::)", user.split("each with sentences it stands in:")[1], re.M))
            sizes.append(n)
            if n > 3:
                raise late                                # a big request is not answered in time; a small one is
        return model(system, user, max_tokens)
    monkeypatch.setattr(assistant, "chat", slow_on_big)
    monkeypatch.setattr(draft, "PER_ASK", 8)
    st = run(client)
    assert st["status"] == "done", st.get("error")
    assert max(sizes) > 3 and min(sizes) <= 3                                             # asked again in smaller pieces
    got = client.get("/api/draft/result").json()
    assert {"Spine break", "Page lift"} <= {c["name"] for c in got["concepts"]}            # the answers of the smaller requests are used
    # the one request nothing can go on without is asked once more, and its failing ends the draft with a plain word
    calls = []

    def slow_on_kinds(system, user, max_tokens=1200, model_=None, timeout=600):
        if "Name the 5 to 9 kinds" in user:
            calls.append(1)
            raise late
        return model(system, user, max_tokens)
    monkeypatch.setattr(assistant, "chat", slow_on_kinds)
    st = run(client)
    assert st["status"] == "failed" and "too long" in st["error"] and len(calls) == 2


def test_a_draft_says_when_it_is_weak_because_of_the_model(client, monkeypatch):
    st = run(client)
    assert st["status"] == "done" and st["weak"] == []                                    # the model answered what it was asked: nothing to blame
    # a model whose answers about the phrases are unusable for most of them, and that says nothing of relations
    def poor(system, user, max_tokens=1200, model_=None, timeout=600):
        if "relations between the kinds" in user:
            return {"answer": "I am not sure."}
        got = model(system, user, max_tokens)
        if "each with sentences it stands in:" in user and sum(t["concept"] for t in got["terms"]) < 2:
            return {"text": "These look like terms."}                                     # not in the form asked for
        return got
    monkeypatch.setattr(assistant, "chat", poor)
    monkeypatch.setattr(draft, "PER_ASK", 2)
    st = run(client)
    assert st["status"] == "done", (st.get("error"), st.get("unanswered"), st.get("candidates"))
    assert any("no usable answer for" in w for w in st["weak"]), st["weak"]
    assert draft._weak(0, 100, {}) == [] and draft._weak(3, 100, {}) == [] and draft._weak(2, 4, {}) == []                # a few misses are no weakness
    assert draft._weak(20, 100, {"tree": True, "relations": True, "coverage": True}) == [
        "it gave no usable answer for 20 of 100 phrases", "it did not say which concept is a sort of which", "it did not answer how the kinds are connected", "it did not say which questions are covered"]
