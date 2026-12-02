"""Several workspaces: each has its own files, history and unsaved edits; one is active."""
import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store
from ontodesk.main import app
from ontodesk.versions import spaces
from test_versions import EX, H, LABEL, upload, V1, V2, V3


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


def names(client):
    return [f["name"] for f in client.get("/api/files").json()["files"]]


def rows(client):
    return [(w["name"], w["files"], w["active"]) for w in client.get("/api/workspaces").json()["workspaces"]]


def test_each_workspace_has_its_own_files_history_and_unsaved_edits(ws, client):
    fid = upload(client, "model.ttl", V1).json()["id"]
    upload(client, "model.ttl", V2)
    edit = {"op": "add", "s": EX + "Invoice", "p": LABEL, "o": {"lit": {"v": "Bill", "lang": "en"}}}
    assert client.post("/api/edit", json={"file": fid, "ops": [edit]}, headers=H).status_code == 200
    assert rows(client) == [("Default", 1, True)]

    assert client.post("/api/workspaces", json={"name": "Shop project"}).status_code == 403     # only the app's own page
    made = client.post("/api/workspaces", json={"name": "Shop project"}, headers=H)
    assert made.status_code == 201 and made.json()["name"] == "Shop project"
    wid = made.json()["id"]
    assert names(client) == [] and client.get("/api/files").json()["workspace"]["space"]["name"] == "Shop project"
    assert rows(client) == [("Default", 1, False), ("Shop project", 0, True)]

    same = upload(client, "model.ttl", V3).json()            # the same file name: a separate copy with its own history
    assert same["id"] == fid and same["version"] == 1 and same["versions"] == 0
    assert (ws / ".workspaces" / wid / "model.ttl").read_text(encoding="utf-8") == V3
    assert (ws / "model.ttl").read_text(encoding="utf-8") == V2
    assert next(f for f in client.get("/api/files").json()["files"])["dirty"] == 0

    assert client.post("/api/workspaces/switch", json={"id": "default"}, headers=H).json()["name"] == "Default"
    back = next(f for f in client.get("/api/files").json()["files"])
    assert back["versions"] == 1 and back["dirty"] == 1      # history and the unsaved edit were waiting
    assert names(client) == ["model.ttl"]                    # the other workspace's folder is not listed as a file


def test_rename_delete_and_names(ws, client):
    wid = client.post("/api/workspaces", json={"name": "Shop project"}, headers=H).json()["id"]
    upload(client, "model.ttl", V1)
    assert client.post("/api/workspaces", json={"name": "shop PROJECT"}, headers=H).status_code == 409
    assert client.post("/api/workspaces", json={"name": "   "}, headers=H).status_code == 422
    assert client.post(f"/api/workspaces/{wid}/rename", json={"name": "Library"}, headers=H).json()["name"] == "Library"
    assert client.post("/api/workspaces/default/rename", json={"name": "Main"}, headers=H).status_code == 200
    assert rows(client) == [("Main", 0, False), ("Library", 1, True)]
    assert client.delete("/api/workspaces/default", headers=H).status_code == 400            # it holds the others
    assert client.post("/api/workspaces/switch", json={"id": "nope"}, headers=H).status_code == 404

    gone = client.delete(f"/api/workspaces/{wid}", headers=H).json()                          # the active one: back to the first
    assert gone["active"]["name"] == "Main" and rows(client) == [("Main", 0, True)]
    trash = list((ws / ".workspaces" / ".trash").iterdir())
    assert len(trash) == 1 and (trash[0] / "model.ttl").read_text(encoding="utf-8") == V1    # recoverable by hand
    again = client.post("/api/workspaces", json={"name": "Library"}, headers=H).json()       # the name is free again
    assert again["id"] != "default" and names(client) == []


def test_the_last_workspace_is_reopened_at_start(ws, client, tmp_path):
    wid = client.post("/api/workspaces", json={"name": "Second"}, headers=H).json()["id"]
    upload(client, "model.ttl", V1)
    store.configure(str(ws), [], str(tmp_path / "state"))    # the app starts again, in the folder it was given
    assert spaces.active()["id"] == "default"
    spaces.open_last()
    assert spaces.active() == {"id": wid, "name": "Second"} and names(client) == ["model.ttl"]
    (ws / ".workspaces" / wid).rename(ws / ".workspaces" / "moved-away")
    store.configure(str(ws), [], str(tmp_path / "state"))
    spaces.open_last()                                        # its folder is gone: the first workspace
    assert spaces.active()["id"] == "default"
