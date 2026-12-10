"""A file's path in the form the person's own file manager takes."""

from pathlib import Path

from ontodesk.core import places, store


def test_a_path_inside_wsl_is_given_as_windows_sees_it():
    assert places.windows_form("/mnt/c/Users/ada/models/base.ttl", "Ubuntu") == r"C:\Users\ada\models\base.ttl"
    assert places.windows_form("/mnt/d", "Ubuntu") == "D:\\"
    assert places.windows_form("/home/ada/models/base.ttl", "Ubuntu-22.04") == r"\\wsl$\Ubuntu-22.04\home\ada\models\base.ttl"
    assert places.windows_form("/home/ada/base.ttl", None) == "/home/ada/base.ttl"          # the distribution is not known: the path stays as it is


def test_where_the_app_runs_decides_the_form(monkeypatch, tmp_path):
    monkeypatch.delenv("ONTODESK_WORKSPACE_LABEL", raising=False)
    monkeypatch.setattr(places, "_in_wsl", lambda: False)
    assert places.shown(tmp_path / "base.ttl") == str(tmp_path / "base.ttl")               # on Linux, macOS and Windows itself: the path as it is
    monkeypatch.setattr(places, "_in_wsl", lambda: True)
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    assert places.shown(Path("/mnt/c/work/base.ttl")) == r"C:\work\base.ttl"
    assert places.shown(Path("/home/ada/work/base.ttl")) == r"\\wsl$\Ubuntu\home\ada\work\base.ttl"
    # in a container the folder is a mount: the folder on the host is shown, as far as the app was told it
    monkeypatch.setattr(store, "HOME", Path("/app/workspace"))
    monkeypatch.setenv("ONTODESK_WORKSPACE_LABEL", r"C:\Users\ada\ontodesk\workspace")
    assert places.shown(Path("/app/workspace/sub/base.ttl")) == r"C:\Users\ada\ontodesk\workspace\sub\base.ttl"
    monkeypatch.setenv("ONTODESK_WORKSPACE_LABEL", "./workspace")
    assert places.shown(Path("/app/workspace/base.ttl")) == "./workspace/base.ttl" and places.shown(Path("/app/workspace")) == "./workspace"


def test_the_file_manager_opens_only_at_files_the_app_knows_and_only_on_the_persons_machine(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from ontodesk.main import app, start_up
    start_up(tmp_path / "ws", state_dir=str(tmp_path / "state"))
    (store.WORKSPACE.root / "base.ttl").write_text("@prefix : <https://example.org/b#> .\n:A a :B .\n", encoding="utf-8")
    store.WORKSPACE.invalidate()
    client, H = TestClient(app), {"X-OntoDesk": "1"}
    ran = []
    monkeypatch.setattr(places.subprocess, "Popen", lambda cmd, **kw: ran.append(cmd))
    monkeypatch.setattr(places, "_opener", lambda: "open-it")
    monkeypatch.setattr(places, "_in_wsl", lambda: False)
    monkeypatch.setattr(places.sys, "platform", "linux")
    monkeypatch.delenv("ONTODESK_WORKSPACE_LABEL", raising=False)
    monkeypatch.setattr(store, "LOCAL_FILES", True)
    fid = next(f["id"] for f in client.get("/api/files").json()["files"] if f["name"] == "base.ttl")
    assert client.get("/api/files").json()["canReveal"] is True
    assert client.post("/api/files/reveal", json={"id": fid}, headers=H).status_code == 204 and ran[-1] == ["open-it", str(store.WORKSPACE.root)]      # on Linux: the folder
    assert client.post("/api/files/reveal", json={"what": "workspace"}, headers=H).status_code == 204
    assert client.post("/api/files/reveal", json={"id": "../../etc/passwd"}, headers=H).status_code in (400, 404) and len(ran) == 2          # never a path that is handed in
    assert client.post("/api/files/reveal", json={"id": fid}).status_code == 403                                                              # not from another page
    monkeypatch.setattr(places, "_in_wsl", lambda: True)
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    client.post("/api/files/reveal", json={"id": fid}, headers=H)
    assert ran[-1][0] == "open-it" and ran[-1][1].startswith("/select,\\\\wsl$\\Ubuntu\\") and ran[-1][1].endswith("base.ttl")        # in WSL: Explorer, with the file selected
    monkeypatch.setenv("ONTODESK_WORKSPACE_LABEL", "./workspace")                                                                             # in a container there is no file manager
    assert client.get("/api/files").json()["canReveal"] is False and client.post("/api/files/reveal", json={"id": fid}, headers=H).status_code == 409
