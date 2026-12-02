"""Uploads land in the workspace; replacing a file keeps earlier versions; history per term; going back."""
import json

import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store
from ontodesk.main import app
from ontodesk.versions import tracking
from ontodesk.versions import workspace as wsmod

H = {"X-OntoDesk": "1"}
EX = "http://example.org/"
LABEL = "http://www.w3.org/2000/01/rdf-schema#label"
HEAD = "@prefix ex: <http://example.org/> .\n@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n@prefix owl: <http://www.w3.org/2002/07/owl#> .\n\n"
V1 = HEAD + 'ex:Invoice a owl:Class ;\n    rdfs:label "Invoice"@en .\n\nex:Vendor a owl:Class ;\n    rdfs:label "Vendor"@en .\n'
V2 = HEAD + 'ex:Invoice a owl:Class ;\n    rdfs:label "Supplier invoice"@en ;\n    rdfs:subClassOf ex:Document .\n\nex:Vendor a owl:Class ;\n    rdfs:label "Vendor"@en .\n'
V3 = HEAD + 'ex:Invoice a owl:Class ;\n    rdfs:label "Supplier invoice"@en ;\n    rdfs:subClassOf ex:Document .\n\nex:Payment a owl:Class .\n'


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


def upload(client, name, text):
    return client.post("/api/files", files={"file": (name, text.encode("utf-8"), "text/turtle")}, headers=H)


def test_upload_becomes_an_editable_workspace_file(ws, client):
    r = upload(client, "model.ttl", V1)
    assert r.status_code == 201, r.text
    meta = r.json()
    assert meta["source"] == "workspace" and meta["name"] == "model.ttl" and not meta["replaced"] and meta["version"] == 1
    assert (ws / "model.ttl").read_text() == V1
    files = client.get("/api/files").json()["files"]
    assert [(f["name"], f["source"], f["writable"], f["version"], f["versions"]) for f in files] == [("model.ttl", "workspace", True, 1, 0)]
    assert client.get("/api/graph", params={"files": meta["id"]}).status_code == 200


def test_same_content_again_changes_nothing(ws, client):
    upload(client, "model.ttl", V1)
    r = upload(client, "model.ttl", V1).json()
    assert r["existing"] and not r["replaced"] and r["version"] == 1 and r["versions"] == 0


def test_same_name_replaces_and_keeps_the_previous_version(ws, client):
    a = upload(client, "model.ttl", V1).json()
    b = upload(client, "model.ttl", V2).json()
    assert a["id"] == b["id"] and b["replaced"] and b["version"] == 2 and b["versions"] == 1
    assert (ws / "model.ttl").read_text() == V2
    v = client.get("/api/versions", params={"file": a["id"]}).json()
    assert [(x["n"], x["current"]) for x in v["versions"]] == [(1, False), (2, True)]
    assert (ws / ".ontodesk" / "versions" / a["id"] / "1.ttl").read_text() == V1
    assert (ws / ".ontodesk" / ".gitignore").read_text() == "*\n"
    assert [f["name"] for f in client.get("/api/files").json()["files"]] == ["model.ttl"]      # the history folder is not listed


def test_only_five_earlier_versions_are_kept(ws, client):
    fid = None
    for i in range(8):
        fid = upload(client, "model.ttl", V1 + f'ex:Extra{i} a owl:Class .\n').json()["id"]
    v = client.get("/api/versions", params={"file": fid}).json()
    assert v["current"] == 8 and [x["n"] for x in v["versions"]] == [3, 4, 5, 6, 7, 8] and v["keep"] == 5
    assert sorted(p.name for p in (ws / ".ontodesk" / "versions" / fid).glob("*.ttl")) == ["3.ttl", "4.ttl", "5.ttl", "6.ttl", "7.ttl", "8.ttl"]


def hist(client, fid, name):
    return client.get("/api/history", params={"file": fid, "iri": EX + name}).json()


def test_a_term_has_its_own_versions(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    upload(client, "model.ttl", V3)
    # Invoice changed once (file version 2), so it is at its own version 2 although the file is at version 3
    h = hist(client, fid, "Invoice")
    assert [(v["n"], v["current"], v["fileVersion"]) for v in h["versions"]] == [(1, False, None), (2, True, 2)] and h["current"] == 2
    step = h["versions"][1]
    assert {(s["pDisplay"], s["value"].get("v") or s["value"].get("display")) for s in step["added"]} == {("rdfs:label", "Supplier invoice"), ("rdfs:subClassOf", "ex:Document")}
    assert [(s["pDisplay"], s["value"]["v"]) for s in step["removed"]] == [("rdfs:label", "Invoice")]
    assert all(s["dir"] == "out" for s in step["added"])           # only the term's own statements count
    # Vendor never changed and was then removed from the file: its one version is kept
    vendor = hist(client, fid, "Vendor")
    assert [(v["n"], v["current"]) for v in vendor["versions"]] == [(1, False)] and vendor["current"] is None and not vendor["present"]
    assert vendor["removed"]["file_version"] == 3
    # Payment first appears in file version 3
    payment = hist(client, fid, "Payment")
    assert [(v["n"], v["current"], v["fileVersion"]) for v in payment["versions"]] == [(1, True, 3)] and payment["versions"][0]["reason"].startswith("added")
    # Document is only pointed at by Invoice; that is Invoice's statement, so Document has no versions of its own
    doc = hist(client, fid, "Document")
    assert doc["versions"][0]["status"] == "not in the file"


def test_a_term_that_never_changed_is_at_version_1(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)                                 # only Invoice differs
    h = hist(client, fid, "Vendor")
    assert [(v["n"], v["current"], v["status"]) for v in h["versions"]] == [(1, True, "only version")] and h["current"] == 1


def test_switching_the_file_moves_the_terms_back_without_new_numbers(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    client.post("/api/restore", json={"file": fid, "version": 1}, headers=H)
    h = hist(client, fid, "Invoice")
    assert [(v["n"], v["current"]) for v in h["versions"]] == [(1, True), (2, False)]
    client.post("/api/restore", json={"file": fid, "version": 2}, headers=H)
    assert [(v["n"], v["current"]) for v in hist(client, fid, "Invoice")["versions"]] == [(1, False), (2, True)]


def test_a_term_keeps_its_history_after_the_file_versions_are_gone(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)                                 # Invoice changes here, in file version 2
    for i in range(8):                                              # eight more uploads that leave Invoice alone
        upload(client, "model.ttl", V2 + f'ex:Extra{i} a owl:Class .\n')
    files = client.get("/api/versions", params={"file": fid}).json()
    assert min(v["n"] for v in files["versions"]) > 2               # file versions 1 and 2 are no longer kept
    h = hist(client, fid, "Invoice")
    assert [(v["n"], v["current"]) for v in h["versions"]] == [(1, False), (2, True)]
    assert [(s["pDisplay"], s["value"]["v"]) for s in h["versions"][1]["removed"]] == [("rdfs:label", "Invoice")]
    # and it can still be switched back to its version 1
    r = client.post("/api/restore", json={"file": fid, "version": 1, "iri": EX + "Invoice"}, headers=H)
    assert r.status_code == 200 and r.json()["restored"] == 3


def test_only_five_earlier_versions_of_a_term_are_kept(ws, client):
    fid = None
    for i in range(9):
        fid = upload(client, "model.ttl", HEAD + f'ex:Invoice a owl:Class ;\n    rdfs:label "Invoice {i}"@en .\n').json()["id"]
    h = hist(client, fid, "Invoice")
    assert [v["n"] for v in h["versions"]] == [4, 5, 6, 7, 8, 9] and h["current"] == 9 and h["keep"] == 5


def test_history_is_rebuilt_for_a_file_versioned_before_terms_had_versions(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    (ws / ".ontodesk" / "versions" / fid / "nodes.json").unlink()       # as written by the earlier release
    h = hist(client, fid, "Invoice")
    assert [(v["n"], v["current"]) for v in h["versions"]] == [(1, False), (2, True)]


def test_go_back_to_an_earlier_version_of_the_file(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    r = client.post("/api/restore", json={"file": fid, "version": 1}, headers=H)
    assert r.status_code == 200, r.text
    assert (ws / "model.ttl").read_text() == V1 and r.json()["version"] == 1
    vers = lambda: client.get("/api/versions", params={"file": fid}).json()
    # going back makes version 1 the current one: no new number, and version 2 is still there
    assert [(x["n"], x["current"]) for x in vers()["versions"]] == [(1, True), (2, False)] and vers()["current"] == 1
    assert client.post("/api/restore", json={"file": fid, "version": 2}, headers=H).json()["version"] == 2
    assert (ws / "model.ttl").read_text() == V2
    assert [(x["n"], x["current"]) for x in vers()["versions"]] == [(1, False), (2, True)]
    client.post("/api/restore", json={"file": fid, "version": 1}, headers=H)
    # new content gets the next number, whichever version was current
    assert upload(client, "model.ttl", V3).json()["version"] == 3
    assert [(x["n"], x["current"], x["reason"]) for x in vers()["versions"]] == [(1, False, "first version"), (2, False, "uploaded"), (3, True, "uploaded")]
    # uploading content that is already a version switches to it instead of making a copy
    assert upload(client, "model.ttl", V2).json()["version"] == 2 and [x["n"] for x in vers()["versions"]] == [1, 2, 3]
    assert client.post("/api/restore", json={"file": fid, "version": 99}, headers=H).status_code == 404
    assert client.post("/api/restore", json={"file": fid, "version": 1}).status_code == 403  # needs the app's header


def test_go_back_for_one_term_only(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V3)
    r = client.post("/api/restore", json={"file": fid, "version": 1, "iri": EX + "Invoice"}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["restored"] == 3 and r.json()["dirty"] == 3                         # a draft: nothing on disk yet
    assert (ws / "model.ttl").read_text() == V3
    assert client.post("/api/save", json={"file": fid}, headers=H).status_code == 200
    text = (ws / "model.ttl").read_text()
    assert '"Invoice"@en' in text and "Supplier invoice" not in text and "ex:Document" not in text
    assert "ex:Payment a owl:Class" in text                                             # the rest of the file is untouched
    v = client.get("/api/versions", params={"file": fid}).json()
    assert v["current"] == 3 and [(x["n"], x["reason"]) for x in v["versions"]][-1] == (3, "saved in the app")   # a save is new content: a new version
    # for the term itself this was a return to its version 1: its marker moved, no new number
    assert [(x["n"], x["current"]) for x in hist(client, fid, "Invoice")["versions"]] == [(1, True), (2, False)]


def test_file_restore_refused_while_there_are_unsaved_changes(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    op = {"op": "replace", "s": EX + "Vendor", "p": LABEL, "old": {"lit": {"v": "Vendor", "lang": "en"}}, "new": {"lit": {"v": "Supplier", "lang": "en"}}}
    assert client.post("/api/edit", json={"file": fid, "ops": [op]}, headers=H).status_code == 200
    r = client.post("/api/restore", json={"file": fid, "version": 1}, headers=H)
    assert r.status_code == 409 and r.json()["code"] == "unsaved"
    assert (ws / "model.ttl").read_text() == V2


def test_delete_moves_the_file_to_the_trash(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    assert client.delete(f"/api/files/{fid}", headers=H).status_code == 204
    assert not (ws / "model.ttl").exists() and len(list((ws / ".ontodesk" / "trash").glob("*_model.ttl"))) == 1
    assert client.get("/api/files").json()["files"] == []


def test_protected_file_is_not_replaced(ws, client):
    (ws / "locked.ttl").write_text(V1)
    (ws / ".ontodesk.toml").write_text('protected = ["locked.ttl"]\n')
    store.WORKSPACE.invalidate()
    r = upload(client, "locked.ttl", V2)
    assert r.status_code == 403 and (ws / "locked.ttl").read_text() == V1


def test_bad_turtle_is_rejected_and_nothing_is_written(ws, client):
    assert upload(client, "bad.ttl", "this is not turtle").status_code == 400
    assert not (ws / "bad.ttl").exists()
    assert upload(client, "../escape.ttl", V1).status_code == 201 and (ws / "escape.ttl").exists()      # only the file name is used


def test_earlier_uploads_are_moved_into_the_workspace(ws, client, tmp_path):
    up = store.UPLOAD_DIR
    up.mkdir()
    for fid, name, text, when in (("a" * 12, "old.ttl", V1, "2026-11-01T10:00:00+00:00"), ("b" * 12, "old.ttl", V2, "2026-11-02T10:00:00+00:00"),
                                  ("c" * 12, "mine.ttl", V1, "2026-11-03T10:00:00+00:00")):
        (up / f"{fid}.ttl").write_text(text)
        (up / f"{fid}.json").write_text(json.dumps({"id": fid, "name": name, "uploaded": when, "size": 1, "triples": 1}))
    (ws / "mine.ttl").write_text(V3)                         # already in the workspace: must not be overwritten
    store.WORKSPACE.invalidate()
    assert tracking.migrate_uploads() == 3
    assert (ws / "old.ttl").read_text() == V2 and (ws / "mine.ttl").read_text() == V3
    old = client.get("/api/versions", params={"file": wsmod.workspace_id("old.ttl")}).json()
    assert [x["n"] for x in old["versions"]] == [1, 2]
    mine = client.get("/api/versions", params={"file": wsmod.workspace_id("mine.ttl")}).json()
    assert [(x["n"], x["reason"], x["current"]) for x in mine["versions"]] == [(1, "first version", True), (2, "an earlier upload", False)]
    assert not list(up.glob("*.ttl")) and len(list((up / "migrated").glob("*.ttl"))) == 3
    assert tracking.migrate_uploads() == 0


def test_change_made_outside_the_app_becomes_a_version(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    (ws / "model.ttl").write_text(V3)                         # another editor, or git pull
    assert upload(client, "model.ttl", V1).json()["version"] == 1          # V1 is already version 1
    v = client.get("/api/versions", params={"file": fid}).json()
    assert [(x["n"], x["reason"], x["current"]) for x in v["versions"]] == [(1, "first version", True), (2, "uploaded", False), (3, "changed outside the app", False)]
    assert (ws / ".ontodesk" / "versions" / fid / "3.ttl").read_text() == V3
    # the outside change is in the terms' history too: Payment appeared with it
    assert hist(client, fid, "Payment")["versions"][0]["reason"] == "added: changed outside the app"


def test_index_from_the_first_release_is_cleaned_up(ws, client):
    """The first release gave a new number on every go-back, leaving copies. They are dropped on first use."""
    fid = upload(client, "model.ttl", V2).json()["id"]
    d = ws / ".ontodesk" / "versions" / fid
    d.mkdir(parents=True)
    import hashlib
    rev = lambda t: hashlib.sha256(t.encode()).hexdigest()[:16]
    for n, text in ((1, V1), (2, V2), (3, V1)):
        (d / f"{n}.ttl").write_text(text)
    (d / "index.json").write_text(json.dumps({"current": 4, "versions": [
        {"n": 1, "saved": "2026-12-02T10:00:00+00:00", "size": 1, "rev": rev(V1), "reason": "replaced by an upload"},
        {"n": 2, "saved": "2026-12-02T10:05:00+00:00", "size": 1, "rev": rev(V2), "reason": "before going back to version 1"},
        {"n": 3, "saved": "2026-12-02T10:06:00+00:00", "size": 1, "rev": rev(V1), "reason": "before going back to version 2"}]}))
    assert client.post("/api/restore", json={"file": fid, "version": 1}, headers=H).json()["version"] == 1
    v = client.get("/api/versions", params={"file": fid}).json()
    assert [(x["n"], x["current"]) for x in v["versions"]] == [(1, True), (2, False)]
    assert (ws / "model.ttl").read_text() == V1 and not (d / "3.ttl").exists()


def test_look_at_a_term_version_without_changing_anything(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V3)                                 # Invoice now points to ex:Document; Vendor is gone
    before = (ws / "model.ttl").read_text()
    r = client.post("/api/restore", json={"file": fid, "version": 1, "iri": EX + "Invoice", "preview": True}, headers=H)
    assert r.status_code == 200, r.text
    p = r.json()
    assert {(s["pDisplay"], s["value"].get("v") or s["value"].get("display")) for s in p["content"]} == {("rdf:type", "owl:Class"), ("rdfs:label", "Invoice")}
    assert [(s["pDisplay"], s["value"]["v"]) for s in p["toAdd"]] == [("rdfs:label", "Invoice")]
    assert {(s["pDisplay"], s["value"].get("v") or s["value"].get("display")) for s in p["toRemove"]} == {("rdfs:label", "Supplier invoice"), ("rdfs:subClassOf", "ex:Document")}
    assert p["writable"] and p["problem"] is None and p["otherUnsaved"] == 0 and p["fileVersionNow"] == 2
    assert (ws / "model.ttl").read_text() == before                 # nothing written
    assert client.get("/api/changes", params={"file": fid}).json()["dirty"] == 0   # and no unsaved change either
    # going the other way: version 2 of Invoice points to ex:Document, which the file does not describe -> named as missing
    client.post("/api/restore", json={"file": fid, "version": 1, "iri": EX + "Invoice"}, headers=H)
    client.post("/api/save", json={"file": fid}, headers=H)
    p2 = client.post("/api/restore", json={"file": fid, "version": 2, "iri": EX + "Invoice", "preview": True}, headers=H).json()
    assert [m["display"] for m in p2["missing"]] == ["ex:Document"]


def test_what_changed_in_each_version_of_the_file(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)                                 # Invoice changed
    upload(client, "model.ttl", V3)                                 # Vendor removed, Payment added
    d = client.get("/api/versions/changes", params={"file": fid}).json()
    rows = {v["n"]: v for v in d["versions"]}
    assert rows[1]["comparedWith"] is None and "terms" not in rows[1]
    assert (rows[2]["comparedWith"], rows[2]["changed"], rows[2]["added"], rows[2]["removed"]) == (1, 1, 0, 0)
    assert [(t["display"], t["kind"]) for t in rows[2]["terms"]] == [("ex:Invoice", "changed")]
    assert (rows[3]["changed"], rows[3]["added"], rows[3]["removed"]) == (0, 1, 1) and rows[3]["current"]
    assert [(t["display"], t["kind"]) for t in rows[3]["terms"]] == [("ex:Payment", "added"), ("ex:Vendor", "removed")]
    assert rows[3]["addedIris"] == [EX + "Payment"] and rows[2]["changedIris"] == [EX + "Invoice"]
    only = client.get("/api/versions/changes", params={"file": fid, "version": 3}).json()
    assert [v["n"] for v in only["versions"]] == [3]
    one = client.get("/api/versions/term", params={"file": fid, "version": 2, "iri": EX + "Invoice"}).json()
    side = lambda rows_: {(r["pDisplay"], r["value"].get("v") or r["value"].get("display")) for r in rows_}
    assert one["comparedWith"] == 1 and side(one["before"]) == {("rdf:type", "owl:Class"), ("rdfs:label", "Invoice")}
    assert ("rdfs:subClassOf", "ex:Document") in side(one["after"])


def test_clear_history_keeps_contents_and_unsaved_edits(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    upload(client, "model.ttl", V3)
    other = upload(client, "other.ttl", V1).json()["id"]
    edit = {"op": "add", "s": EX + "Invoice", "p": LABEL, "o": {"lit": {"v": "Bill", "lang": "en"}}}
    assert client.post("/api/edit", json={"file": fid, "ops": [edit]}, headers=H).status_code == 200
    pre = client.get("/api/clear").json()["history"]
    assert (pre["files"], pre["versions"]) == (1, 2) and [(f["name"], f["versions"], f["unsaved"]) for f in pre["perFile"]] == [("model.ttl", 2, True), ("other.ttl", 0, False)]
    assert client.post("/api/clear", json={"what": "history"}).status_code == 403          # only the app's own page
    assert client.post("/api/clear", json={"what": "all"}, headers=H).status_code == 422
    r = client.post("/api/clear", json={"what": "history"}, headers=H)
    assert r.status_code == 200 and r.json()["versions"] == 2 and r.json()["moved"] == []
    assert (ws / "model.ttl").read_text(encoding="utf-8") == V3 and (ws / "other.ttl").exists()
    assert not (ws / wsmod.VERSIONS_DIR / "versions").exists()
    files = {f["id"]: f for f in client.get("/api/files").json()["files"]}
    assert files[fid]["versions"] == 0 and files[fid]["dirty"] == 1 and other in files
    assert len(client.get("/api/versions", params={"file": fid}).json()["versions"]) == 1
    upload(client, "model.ttl", V2)                                                                      # history starts again
    assert client.get("/api/clear").json()["history"]["versions"] == 1


def test_clear_workspace_moves_files_to_trash_and_keeps_protected_ones(ws, client, tmp_path):
    (ws / ".ontodesk.toml").write_text('protected = ["locked.ttl"]\n', encoding="utf-8")
    store.configure(str(ws), [], str(tmp_path / "state"))
    (ws / "locked.ttl").write_text(V1, encoding="utf-8")
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    edit = {"op": "add", "s": EX + "Invoice", "p": LABEL, "o": {"lit": {"v": "Bill", "lang": "en"}}}
    client.post("/api/edit", json={"file": fid, "ops": [edit]}, headers=H)
    pre = client.get("/api/clear").json()["workspace"]
    assert pre["files"] == ["model.ttl"] and pre["kept"] == ["locked.ttl"] and pre["unsaved"] == ["model.ttl"]
    r = client.post("/api/clear", json={"what": "workspace"}, headers=H).json()
    assert r["moved"] == ["model.ttl"] and r["kept"] == ["locked.ttl"] and r["versions"] == 1
    assert not (ws / "model.ttl").exists() and (ws / "locked.ttl").exists()
    trash = list((ws / wsmod.VERSIONS_DIR / "trash").iterdir())
    assert len(trash) == 1 and trash[0].read_text(encoding="utf-8") == V2                  # recoverable by hand
    assert [f["name"] for f in client.get("/api/files").json()["files"]] == ["locked.ttl"]
    again = upload(client, "model.ttl", V1).json()                                                       # a fresh start for that name
    assert again["version"] == 1 and again["versions"] == 0
    assert next(f for f in client.get("/api/files").json()["files"] if f["id"] == again["id"])["dirty"] == 0


def test_clear_history_of_one_file_leaves_the_others(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    other = upload(client, "other.ttl", V1).json()["id"]
    upload(client, "other.ttl", V3)
    assert client.post("/api/clear", json={"what": "file", "file": "0" * 12}, headers=H).status_code == 404
    r = client.post("/api/clear", json={"what": "file", "file": fid}, headers=H)
    assert r.status_code == 200 and r.json()["versions"] == 1
    assert (ws / "model.ttl").read_text(encoding="utf-8") == V2
    files = {f["id"]: f for f in client.get("/api/files").json()["files"]}
    assert files[fid]["versions"] == 0 and files[other]["versions"] == 1
    assert client.get("/api/history", params={"file": other, "iri": EX + "Invoice"}).status_code == 200


def test_remove_one_file_takes_its_history_and_export_place_with_it(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    other = upload(client, "other.ttl", V1).json()["id"]
    state = ws / wsmod.VERSIONS_DIR
    (state / "origins.json").write_text(json.dumps({fid: "/somewhere/model.ttl", other: "/somewhere/other.ttl"}), encoding="utf-8")
    r = client.post("/api/clear", json={"what": "remove", "file": fid}, headers=H)
    assert r.status_code == 200 and r.json()["moved"] == ["model.ttl"] and r.json()["versions"] == 1
    assert not (ws / "model.ttl").exists() and not (state / "versions" / fid).exists()
    assert [p.read_text(encoding="utf-8") for p in (state / "trash").iterdir()] == [V2]
    assert json.loads((state / "origins.json").read_text(encoding="utf-8")) == {other: "/somewhere/other.ttl"}
    assert [f["id"] for f in client.get("/api/files").json()["files"]] == [other]
    again = upload(client, "model.ttl", V3).json()
    assert again["version"] == 1 and again["versions"] == 0


def _add(s, v, p=LABEL):
    return {"op": "add", "s": EX + s, "p": p, "o": {"lit": {"v": v, "lang": "en"}}}


def test_save_and_discard_the_edits_of_one_term(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    ops = [_add("Invoice", "Bill"), _add("Vendor", "Supplier"), _add("Invoice", "Rechnung")]
    assert client.post("/api/edit", json={"file": fid, "ops": ops}, headers=H).status_code == 200
    assert [t["display"] for t in client.get("/api/changes", params={"file": fid}).json()["terms"]] == ["ex:Invoice", "ex:Vendor"]

    r = client.post("/api/save", json={"file": fid, "term": EX + "Invoice"}, headers=H).json()
    assert r["saved"] == 2 and r["dirty"] == 1 and [t["display"] for t in r["terms"]] == ["ex:Vendor"]
    on_disk = (ws / "model.ttl").read_text(encoding="utf-8")
    assert '"Bill"@en' in on_disk and '"Rechnung"@en' in on_disk and "Supplier" not in on_disk     # only that term was written
    assert client.get("/api/versions", params={"file": fid}).json()["current"] == 2                 # a version like any save
    assert '"Supplier"@en' in client.get(f"/api/files/{fid}/source").json()["text"]                 # the other edit is still there, unsaved

    client.post("/api/edit", json={"file": fid, "ops": [_add("Invoice", "Faktura")]}, headers=H)
    r = client.post("/api/discard", json={"file": fid, "term": EX + "Vendor"}, headers=H).json()
    assert r["discarded"] == 1 and r["dirty"] == 1 and [t["display"] for t in r["terms"]] == ["ex:Invoice"]
    text = client.get(f"/api/files/{fid}/source").json()["text"]
    assert "Supplier" not in text and '"Faktura"@en' in text
    assert client.post("/api/discard", json={"file": fid, "term": EX + "Vendor"}, headers=H).status_code == 404   # nothing left of it
    r = client.post("/api/save", json={"file": fid, "term": EX + "Invoice"}, headers=H).json()                    # the last one: an ordinary save
    assert r["saved"] == 1 and r["dirty"] == 0 and '"Faktura"@en' in (ws / "model.ttl").read_text(encoding="utf-8")


def test_edits_that_belong_together_stay_together(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    TYPE, CLASS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type", "http://www.w3.org/2002/07/owl#Class"
    SUB = "http://www.w3.org/2000/01/rdf-schema#subClassOf"
    ops = [{"op": "create", "s": EX + "Document", "statements": [{"p": TYPE, "o": {"iri": CLASS}}]},
           {"op": "add", "s": EX + "Invoice", "p": SUB, "o": {"iri": EX + "Document"}},
           {"op": "rename", "s": EX + "Vendor", "to": EX + "Supplier"}, _add("Supplier", "Supplier")]
    assert client.post("/api/edit", json={"file": fid, "ops": ops}, headers=H).status_code == 200
    # a new term that another edit points to cannot be discarded alone
    r = client.post("/api/discard", json={"file": fid, "term": EX + "Document"}, headers=H)
    assert r.status_code == 409 and r.json()["code"] == "depends" and "ex:Invoice" in r.json()["detail"]
    assert client.get("/api/changes", params={"file": fid}).json()["dirty"] == 4                    # nothing was changed
    # a rename ties the old and the new name: asking for one takes both
    terms = {t["display"]: t["with"] for t in client.get("/api/changes", params={"file": fid}).json()["terms"]}
    assert terms["ex:Supplier"] == ["ex:Vendor"]
    r = client.post("/api/save", json={"file": fid, "term": EX + "Supplier"}, headers=H).json()
    assert r["saved"] == 2 and r["dirty"] == 2
    on_disk = (ws / "model.ttl").read_text(encoding="utf-8")
    assert "ex:Supplier a owl:Class" in on_disk and "ex:Vendor" not in on_disk and "ex:Document" not in on_disk
    r = client.post("/api/discard", json={"file": fid, "term": EX + "Invoice"}, headers=H).json()   # now the new term can go too
    assert client.post("/api/discard", json={"file": fid, "term": EX + "Document"}, headers=H).json()["dirty"] == 0
    assert (ws / "model.ttl").read_text(encoding="utf-8") == on_disk
