"""The workspace is a working copy. A file reaches the actual ontology folder only by an explicit export,
and comes from there only by an explicit update."""
import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store
from ontodesk.main import app
from test_versions import EX, H, V1, V2, V3, upload


@pytest.fixture
def env(tmp_path):
    ws, onto = tmp_path / "workspace", tmp_path / "repo"
    ws.mkdir()
    (onto / "mappings").mkdir(parents=True)
    (onto / ".git").mkdir()
    (onto / ".git" / "model.ttl").write_text("not a target")
    (onto / "mappings" / "model.ttl").write_text(V1)
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(ws), [], str(tmp_path / "state"), str(onto), "the ontology repo")
    yield ws, onto
    store.configure(None, [], str(tmp_path / "state"))


@pytest.fixture
def client():
    return TestClient(app)


def test_working_in_the_workspace_does_not_touch_the_ontology_file(env, client):
    ws, onto = env
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    client.post("/api/restore", json={"file": fid, "version": 1}, headers=H)
    upload(client, "model.ttl", V3)
    assert (onto / "mappings" / "model.ttl").read_text() == V1


def test_export_shows_the_difference_then_overwrites_on_request(env, client):
    ws, onto = env
    fid = upload(client, "model.ttl", V3).json()["id"]              # Invoice changed, Vendor gone, Payment new
    info = client.get("/api/exchange", params={"file": fid}).json()
    assert info["configured"] and info["folder"] == "the ontology repo"
    assert [t["path"] for t in info["targets"]] == ["mappings/model.ttl"]          # the copy under .git is not offered
    t = info["targets"][0]
    assert not t["identical"] and (t["changed"], t["onlyWorkspace"], t["onlyOntology"]) == (1, 1, 1)
    assert [(x["display"], x["kind"]) for x in t["terms"]] == [("ex:Invoice", "changed"), ("ex:Payment", "onlyWorkspace"), ("ex:Vendor", "onlyOntology")]
    one = client.get("/api/exchange/term", params={"file": fid, "target": "mappings/model.ttl", "iri": EX + "Invoice"}).json()
    side = lambda rows: {(r["pDisplay"], r["value"].get("v") or r["value"].get("display")) for r in rows}
    assert side(one["ontology"]) == {("rdf:type", "owl:Class"), ("rdfs:label", "Invoice")}
    assert side(one["workspace"]) == {("rdf:type", "owl:Class"), ("rdfs:label", "Supplier invoice"), ("rdfs:subClassOf", "ex:Document")}
    assert (onto / "mappings" / "model.ttl").read_text() == V1      # looking changed nothing
    r = client.post("/api/exchange", json={"file": fid, "target": "mappings/model.ttl", "direction": "export"}, headers=H)
    assert r.status_code == 200, r.text
    assert (onto / "mappings" / "model.ttl").read_text() == V3
    assert client.get("/api/exchange", params={"file": fid}).json()["targets"][0]["identical"]
    assert client.post("/api/exchange", json={"file": fid, "target": "mappings/model.ttl", "direction": "export"}).status_code == 403   # needs the app's header
    assert client.post("/api/exchange", json={"file": fid, "target": "../x.ttl", "direction": "export"}, headers=H).status_code == 404


def test_update_from_the_ontology_file_makes_a_new_workspace_version(env, client):
    ws, onto = env
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    (onto / "mappings" / "model.ttl").write_text(V3)                # a script or a colleague changed the ontology file
    r = client.post("/api/exchange", json={"file": fid, "target": "mappings/model.ttl", "direction": "import"}, headers=H)
    assert r.status_code == 200 and r.json()["version"] == 3
    assert (ws / "model.ttl").read_text() == V3
    v = client.get("/api/versions", params={"file": fid}).json()
    assert [(x["n"], x["reason"], x["current"]) for x in v["versions"]][-1] == (3, "updated from the ontology file", True)
    h = client.get("/api/history", params={"file": fid, "iri": EX + "Payment"}).json()
    assert h["versions"][0]["reason"] == "added: updated from the ontology file"


def test_exchange_refused_with_unsaved_changes(env, client):
    ws, onto = env
    fid = upload(client, "model.ttl", V2).json()["id"]
    op = {"op": "replace", "s": EX + "Vendor", "p": "http://www.w3.org/2000/01/rdf-schema#label", "old": {"lit": {"v": "Vendor", "lang": "en"}}, "new": {"lit": {"v": "Supplier", "lang": "en"}}}
    assert client.post("/api/edit", json={"file": fid, "ops": [op]}, headers=H).status_code == 200
    for direction in ("export", "import"):
        r = client.post("/api/exchange", json={"file": fid, "target": "mappings/model.ttl", "direction": direction}, headers=H)
        assert r.status_code == 409 and r.json()["code"] == "unsaved"
    assert (onto / "mappings" / "model.ttl").read_text() == V1


def test_without_an_ontology_folder_only_download_is_left(tmp_path, client):
    ws = tmp_path / "workspace"
    ws.mkdir()
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(ws), [], str(tmp_path / "state"))
    fid = upload(client, "model.ttl", V1).json()["id"]
    info = client.get("/api/exchange", params={"file": fid}).json()
    assert not info["configured"] and info["targets"] == []
    r = client.get(f"/api/files/{fid}/download")
    assert r.status_code == 200 and r.text == V1 and "model.ttl" in r.headers["content-disposition"]
    store.configure(None, [], str(tmp_path / "state"))


def test_a_protected_file_is_not_exported_and_not_replaced(env, client):
    ws, onto = env
    (ws / "model.ttl").write_text(V2)
    (ws / ".ontodesk.toml").write_text('protected = ["model.ttl"]\n')
    store.WORKSPACE.invalidate()
    fid = [f["id"] for f in client.get("/api/files").json()["files"] if f["name"] == "model.ttl"][0]
    info = client.get("/api/exchange", params={"file": fid}).json()
    assert info["protected"] and info["targets"][0]["changed"] == 1          # it can still be compared
    for direction in ("export", "import"):
        r = client.post("/api/exchange", json={"file": fid, "target": "mappings/model.ttl", "direction": direction}, headers=H)
        assert r.status_code == 403 and r.json()["code"] == "protected"
    assert (onto / "mappings" / "model.ttl").read_text() == V1 and (ws / "model.ttl").read_text() == V2


def sync_of(client, name="model.ttl"):
    return [f["sync"]["state"] for f in client.get("/api/files").json()["files"] if f["name"] == name][0]


def test_the_listing_says_which_side_changed(env, client):
    ws, onto = env
    fid = upload(client, "model.ttl", V1).json()["id"]              # same as the ontology file
    assert sync_of(client) == "same"
    upload(client, "model.ttl", V2)                                 # the user worked in the workspace
    assert sync_of(client) == "workspaceChanged"
    client.post("/api/exchange", json={"file": fid, "target": "mappings/model.ttl", "direction": "export"}, headers=H)
    assert sync_of(client) == "same"
    (onto / "mappings" / "model.ttl").write_text(V3)                # a script or a colleague changed the ontology file
    assert sync_of(client) == "ontologyChanged"                     # an update is waiting
    upload(client, "model.ttl", V1)                                 # ... and the workspace changed too
    assert sync_of(client) == "bothChanged"
    client.post("/api/exchange", json={"file": fid, "target": "mappings/model.ttl", "direction": "import"}, headers=H)
    assert sync_of(client) == "same" and (ws / "model.ttl").read_text() == V3


def test_a_file_that_never_agreed_just_differs(env, client):
    upload(client, "model.ttl", V2)                                 # uploaded different from the start
    assert sync_of(client) == "differs"


def _label(s, v):
    return {"op": "add", "s": EX + s, "p": "http://www.w3.org/2000/01/rdf-schema#label", "o": {"lit": {"v": v, "lang": "en"}}}


def test_one_term_can_be_exported_or_reverted_by_itself(env, client):
    ws, onto = env
    actual = onto / "mappings" / "model.ttl"                                      # holds V1
    fid = upload(client, "model.ttl", V1).json()["id"]
    assert sync_of(client) == "same"
    client.post("/api/edit", json={"file": fid, "ops": [_label("Invoice", "Bill"), _label("Vendor", "Supplier")]}, headers=H)
    client.post("/api/save", json={"file": fid}, headers=H)
    assert sync_of(client) == "workspaceChanged"
    term = {"file": fid, "target": "mappings/model.ttl"}

    # export only Invoice: the ontology file gets that one line, Vendor keeps waiting
    r = client.post("/api/exchange/term", json={**term, "iri": EX + "Invoice", "direction": "export"}, headers=H)
    assert r.status_code == 200 and r.json()["changed"] == 1 and r.json()["left"] == 1
    written = actual.read_text(encoding="utf-8")
    assert '"Bill"@en' in written and "Supplier" not in written
    assert len(written.splitlines()) == len(V1.splitlines()) + 1                   # one line added, nothing else rewritten
    assert sync_of(client) == "workspaceChanged"                         # still only the workspace that is ahead
    info = client.get("/api/exchange", params={"file": fid}).json()["targets"][0]
    assert [t["display"] for t in info["terms"]] == ["ex:Vendor"]

    # revert Vendor to what the ontology file says: an unsaved edit in the workspace, nothing written yet
    r = client.post("/api/exchange/term", json={**term, "iri": EX + "Vendor", "direction": "revert"}, headers=H).json()
    assert r["changed"] == 1 and r["dirty"] == 1
    assert '"Supplier"@en' in (ws / "model.ttl").read_text(encoding="utf-8")
    client.post("/api/save", json={"file": fid}, headers=H)
    assert "Supplier" not in (ws / "model.ttl").read_text(encoding="utf-8")
    info = client.get("/api/exchange", params={"file": fid}).json()["targets"][0]
    assert info["sameStatements"]                                                 # both say the same now
    assert client.post("/api/exchange/term", json={**term, "iri": EX + "Vendor", "direction": "revert"}, headers=H).json()["changed"] == 0


def test_single_terms_are_not_exported_once_the_ontology_file_moved_on(env, client):
    ws, onto = env
    actual = onto / "mappings" / "model.ttl"                                      # holds V1
    fid = upload(client, "model.ttl", V1).json()["id"]
    assert sync_of(client) == "same"
    client.post("/api/edit", json={"file": fid, "ops": [_label("Invoice", "Bill")]}, headers=H)
    client.post("/api/save", json={"file": fid}, headers=H)
    actual.write_text(V3, encoding="utf-8")                         # someone else changed it meanwhile
    r = client.post("/api/exchange/term", json={"file": fid, "target": "mappings/model.ttl", "iri": EX + "Invoice", "direction": "export"}, headers=H)
    assert r.status_code == 409 and r.json()["code"] == "both_changed"
    assert actual.read_text(encoding="utf-8") == V3
    # a term the ontology file has and the workspace lacks can still be brought in
    r = client.post("/api/exchange/term", json={"file": fid, "target": "mappings/model.ttl", "iri": EX + "Payment", "direction": "revert"}, headers=H).json()
    assert r["changed"] == 1 and r["dirty"] == 2 - 1
    assert "ex:Payment" in client.get(f"/api/files/{fid}/source").json()["text"]
