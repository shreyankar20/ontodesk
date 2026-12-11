"""Competency questions put to an ontology file: split into parts, judged part by part, kept with the workspace."""

import pytest
from fastapi.testclient import TestClient

from ontodesk.core import assistant, questions, store
from ontodesk.main import app, start_up

H = {"X-OntoDesk": "1"}
TTL = """@prefix : <https://example.org/bindery#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

:Fault a owl:Class ; rdfs:label "Fault" .
:SpineBreak a owl:Class ; rdfs:subClassOf :Fault ; rdfs:label "Spine break" .
:Material a owl:Class ; rdfs:label "Material" .
:hasCause a owl:ObjectProperty ; rdfs:label "has cause" ; rdfs:domain :Fault ; rdfs:range :Material .
:thickness a owl:DatatypeProperty ; rdfs:label "thickness" ; rdfs:domain :Material .
"""
QS = ["Which material causes a fault, and which supplier delivered it?", "How thick is a material?"]
asked = []


def model(system, user, max_tokens=1200, model=None, timeout=600):
    asked.append(user)
    if "Split each into its simple parts" in user:
        return {"questions": [{"n": 1, "parts": ["Which material causes a fault?", "Which supplier delivered a material?"]}]}
    assert "- Fault\n  - Spine break" in user and "- Fault --has cause--> Material" in user and "- Material . thickness" in user      # the ontology as it is in the file
    assert "Bindery term" not in user                                                    # the vocabulary is no ontology
    out = []
    for n, q in enumerate([ln.split(". ", 1)[1] for ln in user.split("Questions it should be able to answer:")[1].splitlines() if ln.startswith("Q")], 1):
        ok = "supplier" not in q.lower()
        out.append({"n": n, "covered": ok, "how": "Material . thickness" if "thick" in q else "Fault --has cause--> Material" if ok else "", "missing": "" if ok else "no class for supplier"})
    return {"questions": out}


@pytest.fixture
def client(tmp_path, monkeypatch):
    start_up(tmp_path / "bindery", state_dir=str(tmp_path / "state"))
    (store.WORKSPACE.root / "bindery.ttl").write_text(TTL, encoding="utf-8")
    monkeypatch.setattr(assistant, "chat", model)
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "gateway", "url": "http://x", "model": "stand-in", "key": "", "auth": "bearer", "keyFrom": None})
    asked.clear()
    return TestClient(app)


F = "bindery.ttl"
OTHER = """@prefix : <https://example.org/store#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
:Supplier a owl:Class ; rdfs:label "Supplier" .
"""


def test_questions_are_kept_and_checked_part_by_part_against_their_file(client):
    client.post("/api/vocab/terms", json={"label": "Bindery term", "definition": "A term, not a class."}, headers=H)
    st = client.get("/api/questions").json()
    assert st["files"] == {} and st["available"] == [F] and st["unfiled"] == []
    assert client.put("/api/questions", json={"file": "nowhere.ttl", "questions": QS}, headers=H).status_code == 404
    st = client.put("/api/questions", json={"file": F, "questions": "1. " + QS[0] + "\n2. " + QS[1]}, headers=H).json()
    assert st["files"][F] == {"questions": QS, "result": None}
    r = client.post("/api/questions/check", json={"file": F}, headers=H)
    assert r.status_code == 200, r.text
    res = r.json()["files"][F]["result"]
    assert res["files"] == [F] and res["classes"] == 3 and res["relations"] == 1 and res["attributes"] == 1 and not res.get("stale")
    first, second = res["coverage"]
    assert first["covered"] is False and [p["covered"] for p in first["parts"]] == [True, False] and first["missing"] == "no class for supplier"
    assert second["covered"] is True and second["how"] == "Material . thickness" and second["parts"] == []
    # a second check does not split the same questions again
    n = sum("Split each" in u for u in asked)
    assert client.post("/api/questions/check", json={"file": F}, headers=H).status_code == 200 and sum("Split each" in u for u in asked) == n == 1
    # the questions and the last check are there after a restart of the page; a changed question marks the check as old
    assert client.get("/api/questions").json()["files"][F]["result"]["coverage"] == res["coverage"]
    assert client.put("/api/questions", json={"file": F, "questions": [QS[1]]}, headers=H).json()["files"][F]["result"]["stale"] is True


def test_every_file_has_its_own_questions_and_its_own_check(client):
    (store.WORKSPACE.root / "store.ttl").write_text(OTHER, encoding="utf-8")
    store.WORKSPACE.invalidate()
    client.put("/api/questions", json={"file": F, "questions": [QS[1]]}, headers=H)
    st = client.put("/api/questions", json={"file": "store.ttl", "questions": ["Which supplier delivers which material?"]}, headers=H).json()
    assert st["available"] == [F, "store.ttl"] and st["files"][F]["questions"] == [QS[1]] and st["files"]["store.ttl"]["questions"] == ["Which supplier delivers which material?"]
    asked.clear()
    got = client.post("/api/questions/check", json={"file": F}, headers=H).json()["files"]
    assert got[F]["result"]["files"] == [F] and got["store.ttl"]["result"] is None
    assert all("Supplier" not in u for u in asked)                                       # only the file that is asked is shown to the model
    # both go out together: a sheet per file, or a first column that names the file
    lines = client.post("/api/questions/export", json={"kind": "csv", "what": "questions"}).content.decode("utf-8-sig").splitlines()
    assert lines[0].startswith("File,No.,Question") and lines[1].startswith(F + ",1,How thick") and any(ln.startswith("store.ttl,1,Which supplier") and ",not checked," in ln for ln in lines)
    one = client.post("/api/questions/export", json={"kind": "csv", "what": "questions", "files": ["store.ttl"]}).content.decode("utf-8-sig").splitlines()
    assert one[0].startswith("No.,Question") and len(one) == 2
    openpyxl = pytest.importorskip("openpyxl")
    import io
    book = openpyxl.load_workbook(io.BytesIO(client.post("/api/questions/export", json={"kind": "xlsx", "what": "questions"}).content))
    assert book.sheetnames == [F, "store.ttl"] and book["store.ttl"]["B2"].value == "Which supplier delivers which material?"
    # a file that is gone is not shown, and comes back with its questions
    (store.WORKSPACE.root / "store.ttl").unlink()
    store.WORKSPACE.invalidate()
    assert list(client.get("/api/questions").json()["files"]) == [F]


def test_questions_kept_in_the_shape_of_before_are_taken_over(client):
    import json
    kept = store.WORKSPACE.root / ".ontodesk" / "questions.json"
    kept.parent.mkdir(parents=True, exist_ok=True)
    res = {"at": "2026-01-01T00:00:00Z", "files": [F], "questions": QS, "coverage": [{"question": QS[0], "covered": True, "how": "x", "missing": "", "parts": []}]}
    kept.write_text(json.dumps({"questions": QS, "files": [F], "result": res, "parts": [[QS[0]], [QS[1]]], "partsFor": "x"}), encoding="utf-8")
    st = client.get("/api/questions").json()
    assert st["files"][F]["questions"] == QS and st["files"][F]["result"]["coverage"][0]["covered"] is True
    # questions of no file wait, and are given to a file when asked
    kept.write_text(json.dumps({"questions": QS, "files": []}), encoding="utf-8")
    st = client.get("/api/questions").json()
    assert st["files"] == {} and st["unfiled"] == QS
    st = client.post("/api/questions/unfiled", json={"file": F}, headers=H).json()
    assert st["files"][F]["questions"] == QS and st["unfiled"] == []


def test_without_questions_a_file_or_a_model_a_plain_word_comes_back(client, monkeypatch):
    assert client.post("/api/questions/check", json={"file": F}, headers=H).status_code == 422
    assert client.post("/api/questions/check", json={"file": "nowhere.ttl"}, headers=H).status_code == 404
    client.put("/api/questions", json={"file": F, "questions": QS}, headers=H)
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "off", "model": ""})
    r = client.post("/api/questions/check", json={"file": F}, headers=H)
    assert r.status_code == 409 and "assistant" in r.text.lower()
    assert questions.state()["files"][F]["result"] is None


def test_a_sample_sheet_comes_back_as_questions_and_the_questions_go_out_with_their_result(client):
    pytest.importorskip("openpyxl")
    from ontodesk.core import draft
    r = client.post("/api/questions/export", json={"kind": "xlsx", "what": "sample"})
    assert r.status_code == 200 and "competency-questions-sample.xlsx" in r.headers["content-disposition"]
    assert draft.questions_from_file("competency-questions-sample.xlsx", r.content) == questions.SAMPLE          # what the sample shows is what the app reads
    client.put("/api/questions", json={"file": F, "questions": QS}, headers=H)
    client.post("/api/questions/check", json={"file": F}, headers=H)
    out = client.post("/api/questions/export", json={"kind": "csv", "what": "questions"})
    lines = out.content.decode("utf-8-sig").splitlines()
    assert lines[0] == "No.,Question,Part of the question,Answered,How it is answered,What is missing"
    assert lines[1].startswith("1,") and lines[1].endswith(",,1 of 2 parts,Fault --has cause--> Material,no class for supplier")
    assert lines[2] == ",,Which material causes a fault?,yes,Fault --has cause--> Material," and lines[3] == ",,Which supplier delivered a material?,no,,no class for supplier"
    assert lines[4] == "2,How thick is a material?,,yes,Material . thickness,"
    # a result from a draft goes out in the same form
    other = client.post("/api/questions/export", json={"kind": "csv", "what": "questions", "coverage": [{"question": "Which fault has which cause?", "covered": True, "how": "Fault --has cause--> Material", "missing": "", "parts": []}]})
    assert other.content.decode("utf-8-sig").splitlines()[1] == "1,Which fault has which cause?,,yes,Fault --has cause--> Material,"
    assert draft.questions_from_file("competency-questions.csv", out.content) == QS                                   # an export can be taken in again
    book = client.post("/api/questions/export", json={"kind": "xlsx", "what": "questions"})
    assert draft.questions_from_file("competency-questions.xlsx", book.content) == QS
    assert client.post("/api/questions/export", json={"kind": "pdf", "what": "questions"}).status_code == 422


def test_what_is_missing_is_proposed_and_what_is_kept_is_added_to_the_file(client, monkeypatch):
    from rdflib import OWL, RDF, RDFS, Graph, Namespace
    from rdflib.namespace import SKOS, XSD
    client.put("/api/questions", json={"file": F, "questions": QS}, headers=H)
    assert client.post("/api/questions/gaps", json={"file": F}, headers=H).status_code == 422      # nothing is checked yet
    client.post("/api/questions/check", json={"file": F}, headers=H)

    def proposing(system, user, max_tokens=1200, model_=None, timeout=600):
        if "It cannot answer these questions yet" in user:
            assert "G1. Which supplier delivered a material?" in user and "no class for supplier" in user and "- Fault --has cause--> Material" in user
            return {"classes": [{"name": "Supplier", "about": "A company that delivers material.", "under": "", "gap": 1}, {"name": "Material", "about": "Already there.", "gap": 1}],
                    "relations": [{"name": "delivered by", "from": "Material", "to": "Supplier", "meaning": "Who delivered a material.", "gap": 1},
                                  {"name": "goes nowhere", "from": "Material", "to": "Warehouse", "meaning": "No such class.", "gap": 1}],
                    "attributes": [{"name": "delivery date", "of": "Material", "type": "date", "meaning": "When it was delivered.", "gap": 1}]}
        return model(system, user, max_tokens)
    monkeypatch.setattr(assistant, "chat", proposing)
    got = client.post("/api/questions/gaps", json={"file": F}, headers=H)
    assert got.status_code == 200, got.text
    g = got.json()
    assert g["parts"] == ["Which supplier delivered a material?"]
    assert [c["name"] for c in g["classes"]] == ["Supplier"]                              # a class that is there is not proposed again
    assert [(r["name"], r["from"], r["to"]) for r in g["relations"]] == [("delivered by", "Material", "Supplier")]      # an end that is no class: left out
    assert g["attributes"] == [{"name": "delivery date", "of": "Material", "type": "date", "meaning": "When it was delivered.", "for": "Which supplier delivered a material?"}]
    before = (store.WORKSPACE.root / F).read_text()
    assert "Supplier" not in before                                                       # proposing writes nothing
    out = client.post("/api/questions/gaps/add", json={"file": F, "classes": g["classes"], "relations": g["relations"], "attributes": g["attributes"]}, headers=H)
    assert out.status_code == 201, out.text
    assert [(a["name"], a["kind"]) for a in out.json()["added"]] == [("Supplier", "class"), ("delivered by", "relation"), ("delivery date", "attribute")]
    after = (store.WORKSPACE.root / F).read_text()
    assert after.startswith(before.rstrip("\\n"))                                          # what was there stays as it was
    gr = Graph().parse(data=after, format="turtle")
    B = Namespace("https://example.org/bindery#")
    assert (B.Supplier, RDF.type, OWL.Class) in gr and str(gr.value(B.Supplier, SKOS.definition)) == "A company that delivers material."
    assert (B.deliveredBy, RDFS.domain, B.Material) in gr and (B.deliveredBy, RDFS.range, B.Supplier) in gr and (B.deliveredBy, RDF.type, OWL.ObjectProperty) in gr
    assert (B.deliveryDate, RDF.type, OWL.DatatypeProperty) in gr and (B.deliveryDate, RDFS.range, XSD.date) in gr
    assert str(gr.value(B.Supplier, SKOS.editorialNote)) == "Proposed to answer: Which supplier delivered a material?"
    # a second time nothing is added: the names are there
    again = client.post("/api/questions/gaps/add", json={"file": F, "classes": g["classes"], "relations": g["relations"], "attributes": g["attributes"]}, headers=H).json()
    assert again["added"] == [] and sorted(again["skipped"]) == ["Supplier", "delivered by", "delivery date"]
    assert (store.WORKSPACE.root / F).read_text() == after
    # only the parts named are asked about
    assert client.post("/api/questions/gaps", json={"file": F, "parts": ["No such part"]}, headers=H).status_code == 422
