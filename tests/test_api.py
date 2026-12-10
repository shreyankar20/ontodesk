import os
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store
from ontodesk.main import app
from ontodesk.versions import workspace as wsmod
from test_editing import EX, LABEL, COMMENT, OWLAPI, changed_lines, lit

H = {"X-OntoDesk": "1"}


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "repo"
    (root / "onto").mkdir(parents=True)
    (root / "onto" / "main.ttl").write_text(OWLAPI, encoding="utf-8", newline="")
    (root / "locked.ttl").write_text(OWLAPI, encoding="utf-8", newline="")
    (root / "gen.ttl").write_text(OWLAPI, encoding="utf-8", newline="")
    (root / ".ontodesk.toml").write_text('protected = ["locked.ttl"]\ngenerated = ["gen.ttl"]\n')
    (root / ".hidden").mkdir()
    (root / ".hidden" / "x.ttl").write_text(OWLAPI)
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(root), [], str(tmp_path / "state"))
    yield root
    store.configure(None, [], str(tmp_path / "state"))


@pytest.fixture
def client():
    return TestClient(app)


def fid(name):
    return wsmod.workspace_id(name)


def edit(client, file, *ops, **kw):
    return client.post("/api/edit", json={"file": file, "ops": list(ops), **kw}, headers=H)


REPLACE = {"op": "replace", "s": EX + "Invoice", "p": LABEL, "old": lit("Invoice", "en"), "new": lit("Supplier invoice", "en")}


def test_listing_shows_workspace_files_and_flags(ws, client):
    files = {f["name"]: f for f in client.get("/api/files").json()["files"]}
    assert set(files) == {"onto/main.ttl", "locked.ttl", "gen.ttl"}          # dot-folders are skipped
    assert files["onto/main.ttl"]["writable"] and files["onto/main.ttl"]["triples"] > 0
    assert not files["locked.ttl"]["writable"] and files["locked.ttl"]["protected"]
    assert files["gen.ttl"]["generated"] and files["gen.ttl"]["writable"]


def test_edit_goes_to_draft_then_save_changes_one_line(ws, client):
    f = fid("onto/main.ttl")
    r = edit(client, f, REPLACE)
    assert r.status_code == 200, r.text
    assert r.json()["dirty"] == 1 and r.json()["changes"][0]["new"]["v"] == "Supplier invoice"
    assert (ws / "onto/main.ttl").read_text() == OWLAPI                      # nothing on disk yet
    assert "Supplier invoice" in client.get(f"/api/files/{f}/source").json()["text"]   # the view shows the draft
    labels = [l["v"] for l in client.get("/api/node", params={"files": f, "iri": EX + "Invoice"}).json()["lits"] if l["p"] == LABEL]
    assert "Supplier invoice" in labels and "Invoice" not in labels
    r = client.post("/api/save", json={"file": f}, headers=H)
    assert r.status_code == 200 and r.json()["saved"] == 1 and r.json()["dirty"] == 0
    assert changed_lines(OWLAPI, (ws / "onto/main.ttl").read_text()) == (1, 1)
    assert not [p for p in (ws / "onto").iterdir() if p.name.startswith(".")]   # no temp file left behind


def test_discard_and_undo_redo(ws, client):
    f = fid("onto/main.ttl")
    before = client.get(f"/api/files/{f}/source").json()["text"]
    edit(client, f, REPLACE)
    edit(client, f, {"op": "add", "s": EX + "Vendor", "p": COMMENT, "o": lit("who sells")})
    r = client.post("/api/undo", json={"file": f}, headers=H).json()
    assert r["dirty"] == 1 and r["canRedo"]
    assert "who sells" not in client.get(f"/api/files/{f}/source").json()["text"]
    r = client.post("/api/redo", json={"file": f}, headers=H).json()
    assert r["dirty"] == 2 and "who sells" in client.get(f"/api/files/{f}/source").json()["text"]
    client.post("/api/undo", json={"file": f}, headers=H)
    client.post("/api/undo", json={"file": f}, headers=H)
    assert client.get(f"/api/files/{f}/source").json()["text"] == before       # undo is byte-exact
    edit(client, f, REPLACE)
    assert client.post("/api/discard", json={"file": f}, headers=H).json()["dirty"] == 0
    assert client.get(f"/api/files/{f}/source").json()["text"] == before
    assert (ws / "onto/main.ttl").read_text() == OWLAPI


def test_protected_upload_and_guard(ws, client):
    r = edit(client, fid("locked.ttl"), REPLACE)
    assert r.status_code == 403 and r.json()["code"] == "protected"
    assert (ws / "locked.ttl").read_text() == OWLAPI
    up = client.post("/api/files", files={"file": ("u.ttl", OWLAPI.encode(), "text/turtle")}).json()["id"]
    assert edit(client, up, REPLACE).status_code == 200                                               # an upload is a workspace file, so editable
    assert client.post("/api/files", files={"file": ("locked.ttl", (OWLAPI + "\n").encode(), "text/turtle")}).status_code == 403
    assert (ws / "locked.ttl").read_text() == OWLAPI                                                   # a protected file is not replaced by an upload
    f = fid("onto/main.ttl")
    assert client.post("/api/edit", json={"file": f, "ops": [REPLACE]}).status_code == 403            # no X-OntoDesk header
    assert client.post("/api/edit", json={"file": f, "ops": [REPLACE]}, headers={**H, "Origin": "http://evil.example"}).status_code == 403
    assert client.delete(f"/api/files/{f}").status_code == 403                                         # no X-OntoDesk header
    assert client.delete(f"/api/files/{fid('locked.ttl')}", headers=H).status_code == 403              # protected
    assert (ws / "onto/main.ttl").exists() and (ws / "locked.ttl").exists()


def test_cli_protect_and_os_readonly(ws, client, tmp_path):
    store.configure(str(ws), ["onto/*.ttl"], str(tmp_path / "state"))
    assert edit(client, fid("onto/main.ttl"), REPLACE).status_code == 403
    store.configure(str(ws), [], str(tmp_path / "state"))
    os.chmod(ws / "gen.ttl", 0o444)
    try:
        if os.access(ws / "gen.ttl", os.W_OK):
            pytest.skip("running as a user that ignores file permissions")
        assert edit(client, fid("gen.ttl"), REPLACE).status_code == 403
    finally:
        os.chmod(ws / "gen.ttl", 0o644)


def test_broken_config_protects_everything(ws, client):
    (ws / ".ontodesk.toml").write_text("protected = [")
    store.WORKSPACE.invalidate()
    r = edit(client, fid("onto/main.ttl"), REPLACE)
    assert r.status_code == 403 and "settings" in r.json()["detail"]


def test_unknown_ids_and_traversal(ws, client):
    assert client.get("/api/files/../../etc/passwd/source").status_code in (400, 404)
    assert client.get("/api/files/000000000000/source").status_code == 404
    assert edit(client, "../../etc/passwd", REPLACE).status_code == 400
    outside = ws.parent / "outside.ttl"
    outside.write_text(OWLAPI)
    os.symlink(outside, ws / "link.ttl")
    store.WORKSPACE.invalidate()
    assert "link.ttl" not in {f["name"] for f in client.get("/api/files").json()["files"]}


def test_stale_rev_is_refused(ws, client):
    f = fid("onto/main.ttl")
    rev = client.get(f"/api/files/{f}/source").json()["rev"]
    assert edit(client, f, REPLACE, rev=rev).status_code == 200
    r = edit(client, f, {"op": "add", "s": EX + "Vendor", "p": COMMENT, "o": lit("x")}, rev=rev)
    assert r.status_code == 409 and r.json()["code"] == "stale"


def test_draft_survives_restart_and_external_change(ws, client):
    f = fid("onto/main.ttl")
    edit(client, f, REPLACE)
    edit(client, f, {"op": "replace", "s": EX + "Vendor", "p": LABEL, "old": lit("Vendor"), "new": lit("Seller")})
    store.drafts.clear(); store._file_cache.clear(); store._model_cache.clear()      # "restart"
    assert client.get("/api/changes", params={"file": f}).json()["dirty"] == 2
    # someone else (git pull) changes the file: one of our edits still applies, the other no longer does
    disk = (ws / "onto/main.ttl").read_text()
    (ws / "onto/main.ttl").write_text(disk.replace('rdfs:label "Vendor" .', 'rdfs:label "Merchant" .') + "\n# pulled\n", newline="")
    st = client.get("/api/changes", params={"file": f}).json()
    assert st["dirty"] == 1 and len(st["conflicts"]) == 1 and st["conflicts"][0]["new"]["v"] == "Seller"
    r = client.post("/api/save", json={"file": f}, headers=H)
    assert r.status_code == 409 and r.json()["code"] == "conflicts"                       # must be reviewed first
    assert client.post("/api/save", json={"file": f, "force": True}, headers=H).status_code == 200
    final = (ws / "onto/main.ttl").read_text()
    assert "Supplier invoice" in final and "Merchant" in final and "# pulled" in final


def test_bom_and_crlf_survive_save(ws, client):
    p = ws / "bom.ttl"
    p.write_bytes(b"\xef\xbb\xbf" + OWLAPI.replace("\n", "\r\n").encode())
    store.WORKSPACE.invalidate()
    f = fid("bom.ttl")
    assert edit(client, f, REPLACE).status_code == 200
    assert client.post("/api/save", json={"file": f}, headers=H).status_code == 200
    raw = p.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"Supplier invoice" in raw and b"\n" not in raw.replace(b"\r\n", b"")


def test_broken_and_rdfstar_files_are_listed_with_error(ws, client):
    (ws / "conflict.ttl").write_text(OWLAPI + "<<<<<<< HEAD\n:a :b :c .\n=======\n>>>>>>> other\n")
    (ws / "star.ttl").write_text("@prefix : <http://ex.org/> .\n<< :a :b :c >> :p 1 .\n")
    store.WORKSPACE.invalidate()
    files = {f["name"]: f for f in client.get("/api/files").json()["files"]}
    assert files["conflict.ttl"]["error"] and not files["conflict.ttl"]["writable"]
    assert files["star.ttl"]["error"]
    assert client.get("/api/graph", params={"files": fid("star.ttl")}).status_code == 422
    assert client.get("/api/files").status_code == 200


def test_same_blank_label_in_two_files_is_not_merged(ws, client):
    (ws / "b1.ttl").write_text("@prefix : <http://ex.org/> .\n:a :p _:x . _:x :q 1 .\n")
    (ws / "b2.ttl").write_text("@prefix : <http://ex.org/> .\n:b :p _:x . _:x :q 2 .\n")
    store.WORKSPACE.invalidate()
    g = client.get("/api/graph", params={"files": f"{fid('b1.ttl')},{fid('b2.ttl')}"}).json()
    assert sum(1 for n in g["nodes"] if n["kind"] == "blank") == 2


def test_with_several_files_open_the_view_and_the_checks_say_which_file_a_term_belongs_to(ws, client):
    head = "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
    (ws / "press.ttl").write_text(head + "@prefix : <http://ex.org/press#> .\n:Press a owl:Class ; rdfs:label \"Press\" ; rdfs:comment \"A machine that presses.\" .\n")
    (ws / "glue.ttl").write_text(head + "@prefix : <http://ex.org/glue#> .\n:Glue a owl:Class .\n:HotMelt a owl:Class ; rdfs:subClassOf :Glue .\n")
    store.WORKSPACE.invalidate()
    press, glue = fid("press.ttl"), fid("glue.ttl")
    g = client.get("/api/graph", params={"files": f"{press},{glue}"}).json()
    assert g["classFiles"] == {"http://ex.org/press#Press": [press], "http://ex.org/glue#Glue": [glue], "http://ex.org/glue#HotMelt": [glue]}
    q = client.get("/api/quality", params={"files": f"{press},{glue}"}).json()
    by = {x["name"]: x for x in q["byFile"]}
    assert set(by) == {"press.ttl", "glue.ttl"}                                          # no group for terms of no file when there are none
    count = lambda x: sum(c["count"] for c in x["checks"])                               # noqa: E731
    assert count(by["glue.ttl"]) > count(by["press.ttl"])                                # the terms without label and definition are in glue.ttl
    assert all(it["iri"].startswith("http://ex.org/glue#") for c in by["glue.ttl"]["checks"] for it in c["items"])
    assert sum(count(x) for x in q["byFile"]) >= sum(c["count"] for c in q["checks"])    # nothing is lost by sorting per file
    assert all("_all" not in c for x in q["byFile"] for c in x["checks"])
    # one file open: the report is that file's, there is nothing to sort
    assert client.get("/api/quality", params={"files": glue}).json()["byFile"] == []


def test_external_change_is_picked_up_without_restart(ws, client):
    f = fid("onto/main.ttl")
    assert "Changed outside" not in client.get(f"/api/files/{f}/source").json()["text"]
    p = ws / "onto/main.ttl"
    p.write_text(OWLAPI.replace('"Vendor"', '"Changed outside"'), newline="")
    os.utime(p, None)
    assert "Changed outside" in client.get(f"/api/files/{f}/source").json()["text"]
    g = client.get("/api/graph", params={"files": f}).json()
    assert any(n.get("label") == "Changed outside" for n in g["nodes"])


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_two_editors_merge_in_git(tmp_path, client):
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "main.ttl").write_text(OWLAPI, newline="")
    git(seed, "init", "-q", "-b", "main"); git(seed, "add", "."); git(seed, "commit", "-qm", "base")
    origin = tmp_path / "origin.git"                      # bare, like a GitLab remote
    git(tmp_path, "clone", "-q", "--bare", str(seed), str(origin))
    clones = []
    for name in ("alice", "bob"):
        git(tmp_path, "clone", "-q", str(origin), name)
        clones.append(tmp_path / name)
    f = fid("main.ttl")

    def session(root, *ops):
        store.configure(str(root), [], str(tmp_path / ("state-" + root.name)))
        for op in ops:
            assert edit(client, f, op).status_code == 200
        assert client.post("/api/save", json={"file": f}, headers=H).status_code == 200
        git(root, "commit", "-qam", "edit")

    # different terms -> clean merge
    session(clones[0], REPLACE, {"op": "add", "s": EX + "Invoice", "p": LABEL, "o": lit("Facture", "fr")})
    session(clones[1], {"op": "replace", "s": EX + "Vendor", "p": LABEL, "old": lit("Vendor"), "new": lit("Seller")},
            {"op": "add", "s": EX + "Vendor", "p": COMMENT, "o": lit("who sells")})
    git(clones[0], "push", "-q", "origin", "HEAD:main")
    r = git(clones[1], "pull", "-q", "--no-rebase", "origin", "main")
    assert r.returncode == 0, r.stdout + r.stderr
    merged = (clones[1] / "main.ttl").read_text()
    assert all(x in merged for x in ("Supplier invoice", "Facture", "Seller", "who sells")) and "<<<<<<<" not in merged
    git(clones[1], "push", "-q", "origin", "HEAD:main")
    git(clones[0], "pull", "-q", "--no-rebase", "origin", "main")

    # the same label changed by both -> a conflict confined to that one line
    session(clones[0], {"op": "replace", "s": EX + "Vendor", "p": LABEL, "old": lit("Seller"), "new": lit("Supplier")})
    session(clones[1], {"op": "replace", "s": EX + "Vendor", "p": LABEL, "old": lit("Seller"), "new": lit("Merchant")})
    git(clones[0], "push", "-q", "origin", "HEAD:main")
    r = git(clones[1], "pull", "-q", "--no-rebase", "origin", "main")
    assert r.returncode != 0
    text = (clones[1] / "main.ttl").read_text()
    block = text[text.index("<<<<<<<"):text.index(">>>>>>>")]
    assert block.count("\n") == 4 and "Supplier" in block and "Merchant" in block
    store.configure(None, [], str(tmp_path / "state"))


def test_uploads_land_in_the_workspace(ws, client):
    up = client.post("/api/files", files={"file": ("u.ttl", OWLAPI.encode(), "text/turtle")}).json()
    assert (ws / "u.ttl").read_text() == OWLAPI
    g = client.get("/api/graph", params={"files": up["id"]}).json()
    assert g["files"][0]["source"] == "workspace" and g["files"][0]["writable"]
    assert client.get("/api/quality", params={"files": up["id"]}).status_code == 200
    assert client.delete(f"/api/files/{up['id']}", headers=H).status_code == 204
    assert not (ws / "u.ttl").exists()


def test_without_a_workspace_uploads_are_kept_as_before(client, tmp_path):
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(None, [], str(tmp_path / "state"))
    up = client.post("/api/files", files={"file": ("u.ttl", OWLAPI.encode(), "text/turtle")}).json()
    g = client.get("/api/graph", params={"files": up["id"]}).json()
    assert g["files"][0]["source"] == "upload" and not g["files"][0]["writable"]
    assert client.delete(f"/api/files/{up['id']}").status_code == 204
