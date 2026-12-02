"""Files on the user's own machine: open a file from where it lives; Export and Update go back to that file."""
import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store
from ontodesk.main import app
from test_versions import H, V1, V2

EDIT = {"op": "add", "s": "http://example.org/Invoice", "p": "http://www.w3.org/2000/01/rdf-schema#comment", "o": {"lit": {"v": "note", "lang": "en"}}}


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(root), [], str(tmp_path / "state"), local_files=True)
    yield root
    store.configure(None, [], str(tmp_path / "state"))


@pytest.fixture
def client():
    return TestClient(app)


def open_file(client, path):
    return client.post("/api/local/open", json={"path": str(path)}, headers=H)


def test_open_from_path_then_export_writes_back_to_that_file(ws, client, tmp_path):
    repo = tmp_path / "some" / "repo"
    repo.mkdir(parents=True)
    src = repo / "model.ttl"
    src.write_text(V1, encoding="utf-8")
    r = open_file(client, src)
    assert r.status_code == 201 and r.json()["origin"] == str(src)
    fid = r.json()["id"]
    assert (ws / "model.ttl").read_text(encoding="utf-8") == V1          # a working copy; the file itself is untouched
    listed = next(f for f in client.get("/api/files").json()["files"] if f["id"] == fid)
    assert listed["origin"] == str(src) and listed["sync"]["state"] == "same"

    assert client.post("/api/edit", json={"file": fid, "ops": [EDIT]}, headers=H).status_code == 200
    assert client.post("/api/save", json={"file": fid}, headers=H).status_code == 200
    assert src.read_text(encoding="utf-8") == V1                         # saving changes the workspace only
    info = client.get("/api/exchange", params={"file": fid}).json()
    assert info["origin"] == str(src) and info["sync"]["state"] == "workspaceChanged"
    t = info["targets"][0]
    assert t["path"] == str(src) and t["full"] == str(src)
    assert client.post("/api/exchange", json={"file": fid, "target": t["path"], "direction": "export"}, headers=H).status_code == 200
    assert '"note"@en' in src.read_text(encoding="utf-8")


def test_update_reads_the_file_it_was_opened_from(ws, client, tmp_path):
    src = tmp_path / "model.ttl"
    src.write_text(V1, encoding="utf-8")
    fid = open_file(client, src).json()["id"]
    src.write_text(V2, encoding="utf-8")                                 # someone changed the actual file
    info = client.get("/api/exchange", params={"file": fid}).json()
    assert info["sync"]["state"] == "ontologyChanged"
    r = client.post("/api/exchange", json={"file": fid, "target": info["targets"][0]["path"], "direction": "import"}, headers=H)
    assert r.status_code == 200 and (ws / "model.ttl").read_text(encoding="utf-8") == V2


def test_two_files_of_one_name_from_different_folders_stay_apart(ws, client, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    (a / "m.ttl").write_text(V1, encoding="utf-8")
    (b / "m.ttl").write_text(V2, encoding="utf-8")
    first, second = open_file(client, a / "m.ttl").json(), open_file(client, b / "m.ttl").json()
    assert first["name"] == "m.ttl" and second["name"] == "m (b).ttl" and first["id"] != second["id"]
    again = open_file(client, a / "m.ttl").json()                        # the same file again is the same workspace file
    assert again["id"] == first["id"]


def test_an_uploaded_file_can_be_given_a_place_to_export_to(ws, client, tmp_path):
    fid = client.post("/api/files", files={"file": ("up.ttl", V1.encode(), "text/turtle")}, headers=H).json()["id"]
    assert client.get("/api/exchange", params={"file": fid}).json()["configured"] is False
    dest = tmp_path / "out" / "up.ttl"
    assert client.post("/api/local/origin", json={"file": fid, "path": str(dest)}, headers=H).status_code == 400   # no such folder
    dest.parent.mkdir()
    r = client.post("/api/local/origin", json={"file": fid, "path": str(dest)}, headers=H).json()
    assert r["origin"] == str(dest) and r["exists"] is False
    info = client.get("/api/exchange", params={"file": fid}).json()
    assert info["configured"] and info["originMissing"] and info["targets"] == []
    assert client.post("/api/exchange", json={"file": fid, "target": str(dest), "direction": "export"}, headers=H).status_code == 200
    assert dest.read_text(encoding="utf-8") == V1                        # the first export creates the file
    assert client.post("/api/local/origin", json={"file": fid, "path": None}, headers=H).json()["origin"] is None


def test_browse_lists_folders_and_turtle_files_only(ws, client, tmp_path):
    d = tmp_path / "look"
    (d / "sub").mkdir(parents=True)
    (d / ".hidden").mkdir()
    (d / "a.ttl").write_text(V1, encoding="utf-8")
    (d / "notes.txt").write_text("x", encoding="utf-8")
    r = client.get("/api/local/browse", params={"dir": str(d)}, headers=H).json()
    assert r["dirs"] == ["sub"] and [f["name"] for f in r["files"]] == ["a.ttl"] and r["parent"] == str(tmp_path)
    assert client.get("/api/local/browse", headers=H).json()["dir"] == str(d)          # starts where you were last


def test_refusals(ws, client, tmp_path):
    (tmp_path / "x.txt").write_text("x", encoding="utf-8")
    assert open_file(client, tmp_path / "x.txt").status_code == 400
    assert open_file(client, tmp_path / "missing.ttl").status_code == 404
    assert open_file(client, "relative.ttl").status_code == 400
    assert client.get("/api/local/browse", params={"dir": str(tmp_path)}).status_code == 403      # not from this app's page
    store.configure(str(ws), [], str(tmp_path / "state"))                 # started without access to local files
    (tmp_path / "ok.ttl").write_text(V1, encoding="utf-8")
    assert open_file(client, tmp_path / "ok.ttl").status_code == 403
    assert client.get("/api/files").json()["localFiles"] is False
