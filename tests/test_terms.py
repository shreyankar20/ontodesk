"""Whole-term operations: create a term, delete it, give it a new IRI (in every file that writes it)."""
import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store
from ontodesk.main import app
from test_versions import H, upload

EX = "http://example.org/"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
OWL = "http://www.w3.org/2002/07/owl#"
HEAD = ("@prefix ex: <http://example.org/> .\n@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n@prefix owl: <http://www.w3.org/2002/07/owl#> .\n\n")
MODEL = HEAD + """# people
ex:Person a owl:Class ;
    rdfs:label "Person"@en .

ex:Author a owl:Class ;
    rdfs:subClassOf ex:Person ,
        [ a owl:Restriction ; owl:onProperty ex:wrote ; owl:someValuesFrom ex:Book ] ;
    rdfs:label "Author"@en .

ex:Book a owl:Class .

ex:wrote a owl:ObjectProperty ;
    rdfs:domain ex:Author ;
    rdfs:range ex:Book .

ex:ada a ex:Author ;
    ex:wrote ex:b1 .

ex:b1 a ex:Book .
"""
OTHER = HEAD + "ex:Shelf a owl:Class .\n\nex:s1 a ex:Shelf ;\n    ex:holds ex:b1 ;\n    rdfs:seeAlso ex:Author .\n"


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


def edit(client, fid, *ops):
    return client.post("/api/edit", json={"file": fid, "ops": list(ops)}, headers=H)


def text_of(client, fid):
    return client.get(f"/api/files/{fid}/source").json()["text"]


def test_create_writes_one_new_block_and_is_one_undo_step(ws, client):
    fid = upload(client, "m.ttl", MODEL).json()["id"]
    before = text_of(client, fid)
    r = edit(client, fid, {"op": "create", "s": EX + "Magazine", "statements": [
        {"p": RDF_TYPE, "o": {"iri": OWL + "Class"}},
        {"p": RDFS + "label", "o": {"lit": {"v": "Magazine", "lang": "en"}}},
        {"p": RDFS + "subClassOf", "o": {"iri": EX + "Book"}}]})
    assert r.status_code == 200, r.text
    after = text_of(client, fid)
    assert after.startswith(before.rstrip("\n"))               # nothing above the new block changed
    added = after[len(before.rstrip("\n")):]
    assert "ex:Magazine" in added and "rdfs:subClassOf ex:Book" in added and '"Magazine"@en' in added
    assert r.json()["dirty"] == 1
    assert client.post("/api/undo", json={"file": fid}, headers=H).status_code == 200
    assert text_of(client, fid) == before


def test_create_refuses_an_iri_that_exists_or_is_not_usable(ws, client):
    fid = upload(client, "m.ttl", MODEL).json()["id"]
    typ = [{"p": RDF_TYPE, "o": {"iri": OWL + "Class"}}]
    assert edit(client, fid, {"op": "create", "s": EX + "Book", "statements": typ}).json()["code"] == "exists"
    assert edit(client, fid, {"op": "create", "s": "no scheme", "statements": typ}).status_code == 400
    assert edit(client, fid, {"op": "create", "s": EX + "X", "statements": []}).status_code == 400


def test_delete_removes_the_terms_own_statements_also_nested_ones(ws, client):
    fid = upload(client, "m.ttl", MODEL).json()["id"]
    r = edit(client, fid, {"op": "delete", "s": EX + "Author"})
    assert r.status_code == 200, r.text
    after = text_of(client, fid)
    assert "ex:Author a owl:Class" not in after and "owl:Restriction" not in after
    assert "# people" in after and 'ex:Person a owl:Class ;\n    rdfs:label "Person"@en .' in after
    # statements of other terms that point to it stay (the user is warned, nothing is removed for them)
    assert "rdfs:domain ex:Author" in after and "ex:ada a ex:Author" in after
    assert client.post("/api/undo", json={"file": fid}, headers=H).status_code == 200
    assert text_of(client, fid) == MODEL


def test_delete_warns_about_terms_that_still_point_to_it(ws, client):
    fid = upload(client, "m.ttl", MODEL).json()["id"]
    imp = client.post("/api/impact", json={"file": fid, "ops": [{"op": "delete", "s": EX + "Book"}]}, headers=H).json()
    assert any(b["kind"] == "referenced" and b["term"] == EX + "Book" for b in imp["breaks"])
    assert edit(client, fid, {"op": "delete", "s": EX + "nothing"}).json()["code"] == "not_found"


def test_rename_changes_every_mention_in_every_file(ws, client):
    a = upload(client, "m.ttl", MODEL).json()["id"]
    b = upload(client, "o.ttl", OTHER).json()["id"]
    plan = client.post("/api/rename", json={"iri": EX + "Author", "to": EX + "Writer", "dryRun": True}, headers=H).json()
    assert plan["applied"] is False and {f["name"]: f["statements"] for f in plan["files"]} == {"m.ttl": 6, "o.ttl": 1}
    assert text_of(client, a) == MODEL
    done = client.post("/api/rename", json={"iri": EX + "Author", "to": EX + "Writer"}, headers=H).json()
    assert done["applied"] is True
    ta, tb = text_of(client, a), text_of(client, b)
    assert "ex:Author" not in ta and "ex:Author" not in tb
    assert ta == MODEL.replace("ex:Author", "ex:Writer") and tb == OTHER.replace("ex:Author", "ex:Writer")
    assert '"Author"@en' in ta                                    # the label is text, not the name
    for fid in (a, b):                                            # an unsaved change in each file, undone per file
        assert client.get("/api/changes", params={"file": fid}).json()["dirty"] == 1
        assert client.post("/api/undo", json={"file": fid}, headers=H).status_code == 200
    assert text_of(client, a) == MODEL and text_of(client, b) == OTHER


def test_rename_of_a_property_and_into_a_namespace_without_prefix(ws, client):
    fid = upload(client, "m.ttl", MODEL).json()["id"]
    r = client.post("/api/rename", json={"iri": EX + "wrote", "to": "http://other.org/v#authored"}, headers=H).json()
    assert r["applied"] is True
    t = text_of(client, fid)
    assert "ex:wrote" not in t and t.count("<http://other.org/v#authored>") == 3


def test_rename_refuses_to_merge_and_lists_files_it_cannot_change(ws, client, tmp_path):
    upload(client, "m.ttl", MODEL)
    r = client.post("/api/rename", json={"iri": EX + "Author", "to": EX + "Person"}, headers=H)
    assert r.status_code == 409 and r.json()["code"] == "exists"
    assert client.post("/api/rename", json={"iri": EX + "Nobody", "to": EX + "Somebody"}, headers=H).status_code == 404
    assert client.post("/api/rename", json={"iri": EX + "Author", "to": "bad iri"}, headers=H).status_code == 400
    # a protected file that mentions the term is reported, not changed
    (ws / "ref.ttl").write_text(OTHER, encoding="utf-8")
    store.configure(str(ws), ["ref.ttl"], str(tmp_path / "state"))
    plan = client.post("/api/rename", json={"iri": EX + "Author", "to": EX + "Writer"}, headers=H).json()
    assert plan["applied"] is True
    assert {f["name"]: f["status"] for f in plan["files"]} == {"m.ttl": "ok", "ref.ttl": "readonly"}
    assert "ex:Author" in (ws / "ref.ttl").read_text(encoding="utf-8")


def test_create_delete_rename_survive_save(ws, client):
    fid = upload(client, "m.ttl", MODEL).json()["id"]
    assert edit(client, fid, {"op": "create", "s": EX + "Essay", "statements": [{"p": RDF_TYPE, "o": {"iri": OWL + "Class"}}]}).status_code == 200
    assert edit(client, fid, {"op": "delete", "s": EX + "b1"}).status_code == 200
    assert client.post("/api/rename", json={"iri": EX + "Essay", "to": EX + "Article"}, headers=H).json()["applied"] is True
    assert client.post("/api/save", json={"file": fid}, headers=H).json()["saved"] == 3
    disk = (ws / "m.ttl").read_text(encoding="utf-8")
    assert "ex:Article a owl:Class" in disk and "ex:b1 a ex:Book" not in disk and "ex:Essay" not in disk
