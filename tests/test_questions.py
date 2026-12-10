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


def test_questions_are_kept_and_checked_part_by_part_against_the_chosen_file(client):
    client.post("/api/vocab/terms", json={"label": "Bindery term", "definition": "A term, not a class."}, headers=H)
    st = client.get("/api/questions").json()
    assert st["questions"] == [] and st["available"] == ["bindery.ttl"] and st["result"] is None
    st = client.put("/api/questions", json={"questions": "1. " + QS[0] + "\n2. " + QS[1], "files": ["bindery.ttl", "nowhere.ttl"]}, headers=H).json()
    assert st["questions"] == QS and st["files"] == ["bindery.ttl"]
    r = client.post("/api/questions/check", json={}, headers=H)
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["files"] == ["bindery.ttl"] and res["classes"] == 3 and res["relations"] == 1 and res["attributes"] == 1 and not res.get("stale")
    first, second = res["coverage"]
    assert first["covered"] is False and [p["covered"] for p in first["parts"]] == [True, False] and first["missing"] == "no class for supplier"
    assert second["covered"] is True and second["how"] == "Material . thickness" and second["parts"] == []
    # a second check does not split the same questions again
    n = sum("Split each" in u for u in asked)
    assert client.post("/api/questions/check", json={}, headers=H).status_code == 200 and sum("Split each" in u for u in asked) == n == 1
    # the questions and the last check are there after a restart of the page; a changed question marks the check as old
    assert client.get("/api/questions").json()["result"]["coverage"] == res["coverage"]
    assert client.put("/api/questions", json={"questions": [QS[1]]}, headers=H).json()["result"]["stale"] is True


def test_without_questions_files_or_a_model_a_plain_word_comes_back(client, monkeypatch):
    assert client.post("/api/questions/check", json={"files": ["bindery.ttl"]}, headers=H).status_code == 422
    client.put("/api/questions", json={"questions": QS}, headers=H)
    assert client.post("/api/questions/check", json={"files": []}, headers=H).status_code == 422
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "off", "model": ""})
    r = client.post("/api/questions/check", json={"files": ["bindery.ttl"]}, headers=H)
    assert r.status_code == 409 and "assistant" in r.text.lower()
    assert questions.state()["result"] is None


def test_a_sample_sheet_comes_back_as_questions_and_the_questions_go_out_with_their_result(client):
    pytest.importorskip("openpyxl")
    from ontodesk.core import draft
    r = client.post("/api/questions/export", json={"kind": "xlsx", "what": "sample"})
    assert r.status_code == 200 and "competency-questions-sample.xlsx" in r.headers["content-disposition"]
    assert draft.questions_from_file("competency-questions-sample.xlsx", r.content) == questions.SAMPLE          # what the sample shows is what the app reads
    client.put("/api/questions", json={"questions": QS, "files": ["bindery.ttl"]}, headers=H)
    client.post("/api/questions/check", json={}, headers=H)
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
