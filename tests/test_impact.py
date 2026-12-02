"""Before a change is applied the app says what it affects. It is advice: the change is never refused."""
import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store
from ontodesk.main import app
from test_versions import H, upload

EX = "http://example.org/"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
OWL = "http://www.w3.org/2002/07/owl#"
HEAD = ("@prefix ex: <http://example.org/> .\n@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n@prefix owl: <http://www.w3.org/2002/07/owl#> .\n\n")
MODEL = HEAD + """ex:hasColumn a owl:ObjectProperty ;
    owl:inverseOf ex:belongsToTable .

ex:belongsToTable a owl:ObjectProperty .

ex:sameKeyAs a owl:ObjectProperty , owl:SymmetricProperty .

ex:Table a owl:Class .

ex:Column a owl:Class .

ex:T1 a ex:Table ;
    ex:hasColumn ex:C1 .

ex:C1 a ex:Column ;
    ex:belongsToTable ex:T1 ;
    ex:sameKeyAs ex:C2 .

ex:C2 a ex:Column ;
    ex:sameKeyAs ex:C1 .

ex:C3 a ex:Column .
"""
OTHER = HEAD + "ex:View a owl:Class .\n\nex:V1 a ex:View ;\n    rdfs:seeAlso ex:C3 .\n"


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(root), [], str(tmp_path / "state"))
    yield root
    store.configure(None, [], str(tmp_path / "state"))


@pytest.fixture
def client():
    return TestClient(app)


def add(s, p, o):
    return {"op": "add", "s": EX + s, "p": p if p.startswith("http") else EX + p, "o": {"iri": o if o.startswith("http") else EX + o}}


def remove(s, p, o):
    return {**add(s, p, o), "op": "remove"}


def impact(client, fid, *ops):
    r = client.post("/api/impact", json={"file": fid, "ops": list(ops)}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def test_an_ordinary_change_has_no_impact(ws, client):
    fid = upload(client, "model.ttl", MODEL).json()["id"]
    i = impact(client, fid, add("C3", RDFS + "seeAlso", "C1"))
    assert i["breaks"] == [] and i["followUps"] == [] and i["notes"] == []
    assert (ws / "model.ttl").read_text() == MODEL                  # asking changes nothing
    assert client.get("/api/changes", params={"file": fid}).json()["dirty"] == 0


def test_pointing_to_a_term_nobody_describes(ws, client):
    fid = upload(client, "model.ttl", MODEL).json()["id"]
    i = impact(client, fid, add("C3", RDFS + "seeAlso", "Nowhere"))
    assert [(b["kind"], b["term"]) for b in i["breaks"]] == [("missing", EX + "Nowhere")]
    # a term of another vocabulary is not this file's to describe
    assert impact(client, fid, add("C3", RDFS + "seeAlso", "http://other.org/X"))["breaks"] == []


def test_a_term_described_in_another_workspace_file_is_not_missing(ws, client):
    fid = upload(client, "model.ttl", MODEL).json()["id"]
    upload(client, "other.ttl", OTHER)
    assert impact(client, fid, add("C3", RDFS + "seeAlso", "V1"))["breaks"] == []


def test_the_other_half_of_an_inverse_pair(ws, client):
    fid = upload(client, "model.ttl", MODEL).json()["id"]
    i = impact(client, fid, add("T1", "hasColumn", "C3"))
    assert [f["ops"] for f in i["followUps"]] == [[add("C3", "belongsToTable", "T1")]]
    # with both halves there is nothing to follow up
    assert impact(client, fid, add("T1", "hasColumn", "C3"), add("C3", "belongsToTable", "T1"))["followUps"] == []
    # removing one half: the other is still there
    i = impact(client, fid, remove("T1", "hasColumn", "C1"))
    assert [f["ops"] for f in i["followUps"]] == [[remove("C1", "belongsToTable", "T1")]]


def test_the_mirror_of_a_symmetric_statement(ws, client):
    fid = upload(client, "model.ttl", MODEL).json()["id"]
    i = impact(client, fid, add("C1", "sameKeyAs", "C3"))         # this file writes sameKeyAs in both directions
    assert [f["ops"] for f in i["followUps"]] == [[add("C3", "sameKeyAs", "C1")]]
    i = impact(client, fid, remove("C1", "sameKeyAs", "C2"))
    assert [f["ops"] for f in i["followUps"]] == [[remove("C2", "sameKeyAs", "C1")]]


def test_a_term_losing_its_type_while_others_point_to_it(ws, client):
    fid = upload(client, "model.ttl", MODEL).json()["id"]
    i = impact(client, fid, remove("C1", RDF_TYPE, "Column"))
    b = [x for x in i["breaks"] if x["kind"] == "referenced"]
    assert len(b) == 1 and b[0]["term"] == EX + "C1" and set(b[0]["terms"]) == {EX + "T1", EX + "C2"}


def test_other_files_that_mention_the_term(ws, client):
    fid = upload(client, "model.ttl", MODEL).json()["id"]
    upload(client, "other.ttl", OTHER)
    i = impact(client, fid, add("C3", RDFS + "seeAlso", "C1"))
    assert [(n["kind"], n["files"]) for n in i["notes"]] == [("otherFiles", ["other.ttl"])]


def test_the_change_is_applied_all_the_same_and_the_warning_stays_until_fixed(ws, client):
    fid = upload(client, "model.ttl", MODEL).json()["id"]
    r = client.post("/api/edit", json={"file": fid, "ops": [add("T1", "hasColumn", "C3")]}, headers=H)
    assert r.status_code == 200                                     # warn only: never refused
    st = client.get("/api/changes", params={"file": fid}).json()
    assert st["dirty"] == 1 and len(st["impact"]["followUps"]) == 1
    client.post("/api/edit", json={"file": fid, "ops": st["impact"]["followUps"][0]["ops"]}, headers=H)
    assert client.get("/api/changes", params={"file": fid}).json()["impact"]["followUps"] == []
    assert client.post("/api/save", json={"file": fid}, headers=H).status_code == 200


def test_bringing_back_a_removed_term_from_its_last_version(ws, client):
    fid = upload(client, "model.ttl", MODEL).json()["id"]
    upload(client, "model.ttl", MODEL.replace("ex:C3 a ex:Column .\n", ""))        # C3 is removed from the file
    p = client.post("/api/restore", json={"file": fid, "version": 1, "iri": EX + "C3", "preview": True}, headers=H).json()
    assert not p["present"] and p["problem"] is None and len(p["toAdd"]) == 1
    assert client.post("/api/restore", json={"file": fid, "version": 1, "iri": EX + "C3"}, headers=H).json()["restored"] == 1
    client.post("/api/save", json={"file": fid}, headers=H)
    assert "ex:C3" in (ws / "model.ttl").read_text()
    h = client.get("/api/history", params={"file": fid, "iri": EX + "C3"}).json()
    assert h["current"] == 1 and h["present"]                       # back at its version 1, no new number


def test_a_pair_the_file_keeps_without_declaring_it(ws, client):
    """No owl:inverseOf anywhere, but every hasPart comes with a partOf back: that is treated as a pair too."""
    rows = "".join(f"ex:W{i} a ex:Whole ;\n    ex:hasPart ex:P{i} .\n\nex:P{i} a ex:Part ;\n    ex:partOf ex:W{i} .\n\n" for i in range(6))
    text = HEAD + "ex:Whole a owl:Class .\n\nex:Part a owl:Class .\n\nex:Spare a ex:Part .\n\n" + rows
    fid = upload(client, "parts.ttl", text).json()["id"]
    i = impact(client, fid, add("W0", "hasPart", "Spare"))
    assert [f["ops"] for f in i["followUps"]] == [[add("Spare", "partOf", "W0")]] and "wherever" in i["followUps"][0]["text"]
    i = impact(client, fid, remove("W1", "hasPart", "P1"))
    assert [f["ops"] for f in i["followUps"]] == [[remove("P1", "partOf", "W1")]]
    # a property used only one way is left alone
    assert impact(client, fid, add("W0", RDFS + "seeAlso", "W1"))["followUps"] == []


def test_unsaved_changes_are_given_term_by_term_for_a_side_by_side_view(ws, client):
    fid = upload(client, "model.ttl", MODEL).json()["id"]
    client.post("/api/edit", json={"file": fid, "ops": [add("C3", RDFS + "seeAlso", "C1"), remove("C1", "sameKeyAs", "C2")]}, headers=H)
    st = client.get("/api/changes", params={"file": fid}).json()
    terms = {t["display"]: t for t in st["terms"]}
    assert set(terms) == {"ex:C3", "ex:C1"}
    side = lambda rows: {(r["pDisplay"], r["value"].get("display")) for r in rows}
    assert side(terms["ex:C3"]["changed"]) - side(terms["ex:C3"]["saved"]) == {("rdfs:seeAlso", "ex:C1")}
    assert side(terms["ex:C1"]["saved"]) - side(terms["ex:C1"]["changed"]) == {("ex:sameKeyAs", "ex:C2")}
    # a change that is undone again leaves nothing to show for that term
    client.post("/api/edit", json={"file": fid, "ops": [remove("C3", RDFS + "seeAlso", "C1")]}, headers=H)
    assert {t["display"] for t in client.get("/api/changes", params={"file": fid}).json()["terms"]} == {"ex:C1"}
