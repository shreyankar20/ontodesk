"""Publish: one package with the vocabulary, the ontology files, the mappings and a page to read."""
import io
import json
import os
import subprocess
import zipfile

import pytest
from fastapi.testclient import TestClient

from ontodesk.core import publish, store, taxonomy
from ontodesk.main import app

H = {"X-OntoDesk": "1"}


@pytest.fixture
def client(tmp_path):
    root = tmp_path / "reading-rooms"
    root.mkdir()
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(root), [], str(tmp_path / "state"))
    yield TestClient(app)
    store.configure(None, [], str(tmp_path / "state"))


def _fill(client):
    t = {n: client.post("/api/vocab/terms", json={"label": n, "definition": d}, headers=H).json()["iri"] for n, d in
         {"Fee": "A sum of money a reader owes.", "Overdue fee": "A fee for a volume returned late.", "Due date": "The date on which a volume has to be back.", "Shelf <mark>": ""}.items()}
    taxonomy.move([t["Overdue fee"]], t["Fee"])
    client.post("/api/vocab/status", json={"iris": [t["Fee"], t["Overdue fee"]], "status": "approved"}, headers=H)
    client.post("/api/vocab/ontology", json={"items": [{"iri": t["Fee"], "kind": "class"}, {"iri": t["Overdue fee"], "kind": "class"}, {"iri": t["Due date"], "kind": "data", "of": t["Fee"], "valueType": "date"}],
                                              "pairs": [{"child": t["Overdue fee"], "parent": t["Fee"]}], "target": {"new": "ontology.ttl", "namespace": "http://example.org/o#"}}, headers=H)
    return t


def test_a_package_holds_the_vocabulary_the_ontology_a_page_to_read_and_says_what_is_inside(client):
    _fill(client)
    got = client.get("/api/publish").json()
    assert got["name"] == "reading-rooms" and got["vocabulary"] == {"terms": 4, "approved": 2, "placed": 2, "trees": 1} and [f["name"] for f in got["ontology"]] == ["ontology.ttl"]
    assert got["history"] == [] and got["suggested"] == "1.0" and got["mappings"] == 0
    r = client.post("/api/publish", json={"version": "1.0", "notes": "First hand-over.\nFees only.", "parts": {}}, headers=H)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip" and "reading-rooms-1.0.zip" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"README.txt", "manifest.json", "documentation.html", "vocabulary/vocabulary.ttl", "ontology/ontology.ttl"} <= names and any(n.startswith("vocabulary/vocabulary.") and n.endswith(("xlsx", "csv")) for n in names)
    manifest = json.loads(z.read("manifest.json"))
    assert manifest["version"] == "1.0" and manifest["counts"] == {"terms": 4, "placed": 2, "ontologyFiles": 1} and all(len(f["sha256"]) == 64 for f in manifest["files"])
    read_me = z.read("README.txt").decode()
    assert "reading-rooms, version 1.0" in read_me and "First hand-over." in read_me and "Open this first" in read_me
    assert "skos:hasTopConcept" in z.read("vocabulary/vocabulary.ttl").decode()        # the vocabulary goes out written for other tools
    page = z.read("documentation.html").decode()
    assert "<h1>reading-rooms</h1>" in page and "Version 1.0" in page and "Fees only." in page
    assert "Overdue fee" in page and "A fee for a volume returned late." in page and "<span>Fee</span><ul><li><span>Overdue fee</span>" in page      # the term, its meaning, the tree
    assert "<td>Overdue fee</td>" in page and "<td>Due date</td>" in page and ">date<" in page and "in the ontology: OverdueFee" in page      # the class, the property with its value, the link
    assert "Shelf &lt;mark&gt;" in page and "<mark>" not in page                                              # what a term is called cannot break the page
    assert "http://" not in page.split("</style>")[0] and "<script src" not in page and "<link" not in page  # nothing is fetched from elsewhere
    # it is noted, newest first, and the next version is proposed
    after = client.get("/api/publish").json()
    assert [h["version"] for h in after["history"]] == ["1.0"] and after["history"][0]["notes"].startswith("First hand-over") and after["suggested"] == "1.1"
    assert after["history"][0]["where"] == "downloaded" and after["history"][0]["files"] == len(manifest["files"])
    # only what is ticked goes in; a look at the page changes nothing
    r = client.post("/api/publish", json={"version": "1.1", "parts": {"vocabulary": False, "documentation": False, "mappings": False}}, headers=H)
    assert set(zipfile.ZipFile(io.BytesIO(r.content)).namelist()) == {"README.txt", "manifest.json", "ontology/ontology.ttl"}
    before = len(client.get("/api/publish").json()["history"])
    assert "<h1>reading-rooms</h1>" in client.post("/api/publish/preview", json={"version": "", "parts": {}}, headers=H).text
    assert len(client.get("/api/publish").json()["history"]) == before
    assert client.post("/api/publish", json={"version": "one point two", "parts": {}}, headers=H).status_code == 422
    assert client.post("/api/publish", json={"version": "2", "parts": {"vocabulary": False, "ontology": [], "mappings": False, "documentation": False}}, headers=H).status_code == 422


def test_a_package_is_written_into_a_folder_and_the_commit_is_tagged(client, tmp_path, monkeypatch):
    _fill(client)
    monkeypatch.setattr(store, "LOCAL_FILES", True)
    out = tmp_path / "hand-over"
    out.mkdir()
    r = client.post("/api/publish/save", json={"version": "1.0", "parts": {}, "folder": str(out)}, headers=H)
    assert r.status_code == 201 and (out / "reading-rooms-1.0.zip").is_file() and r.json()["path"].endswith("reading-rooms-1.0.zip")
    assert client.post("/api/publish/save", json={"version": "1.0", "parts": {}, "folder": str(out)}, headers=H).status_code == 409
    assert client.post("/api/publish/save", json={"version": "1.0", "parts": {}, "folder": str(out), "replace": True}, headers=H).status_code == 201
    assert client.post("/api/publish/save", json={"version": "1.0", "parts": {}, "folder": ""}, headers=H).status_code == 400
    # a tag: only in a repository, and only when everything is committed
    assert client.post("/api/publish", json={"version": "2.0", "parts": {}, "tag": True}, headers=H).status_code == 400
    root = store.WORKSPACE.root
    git = lambda *a: subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.org", *a], cwd=root, capture_output=True, text=True, check=True)      # noqa: E731
    git("init", "-q")
    git("add", "-A")
    r = client.post("/api/publish", json={"version": "2.0", "parts": {}, "tag": True}, headers=H)
    assert r.status_code == 409 and "Commit them first" in r.json()["detail"]
    git("commit", "-qm", "first")
    # a computer where Git does not know who the user is yet: said in plain words, not as a failure of the app
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    r = client.post("/api/publish", json={"version": "2.0", "parts": {}, "tag": True}, headers=H)
    assert r.status_code == 400 and "name and email" in r.json()["detail"]
    git("config", "user.name", "Ada Reader")
    git("config", "user.email", "ada@example.org")
    r = client.post("/api/publish", json={"version": "2.0", "notes": "Second.", "parts": {}, "tag": True}, headers=H)
    assert r.status_code == 200 and r.headers["x-ontodesk-tag"] == "v2.0" and "v2.0" in git("tag", "--list").stdout
    assert client.get("/api/publish").json()["history"][0]["tag"] == "v2.0" and "v2.0" in client.get("/api/publish").json()["git"]["tags"]
    assert client.post("/api/publish", json={"version": "2.0", "parts": {}, "tag": True}, headers=H).status_code == 409      # the tag is there already
    assert publish._next_version([{"version": "2026-03"}]) == "2026-04" and publish._next_version([{"version": "final"}]) == "final-2"
