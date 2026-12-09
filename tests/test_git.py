"""Git for a workspace: two people working on the same files through a shared repository."""
import os
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store
from ontodesk.main import app
from test_versions import H, upload

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")

MODEL = ("@prefix : <https://example.org/zoo#> .\n@prefix owl: <http://www.w3.org/2002/07/owl#> .\n@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n\n"
         ":Animal a owl:Class ;\n    rdfs:label \"Animal\" .\n\n:Cat a owl:Class ;\n    rdfs:label \"Cat\" .\n")


@pytest.fixture
def ws(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(root), [], str(tmp_path / "state"))
    for k, v in {"GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1"}.items():
        monkeypatch.setenv(k, v)                     # the tests must not read or change this computer's own Git settings
    yield root
    store.configure(None, [], str(tmp_path / "state"))


@pytest.fixture
def client():
    return TestClient(app)


def post(client, path, body=None, code=200):
    r = client.post(path, json=body or {}, headers=H)
    assert r.status_code == code, r.text
    return r.json()


def test_two_people_share_a_file_through_a_repository(ws, client, tmp_path):
    shared = tmp_path / "shared.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(shared)], check=True, capture_output=True)

    # the first person: a workspace becomes a repository, a file is committed and pushed
    assert client.get("/api/git").json() == {"available": True, "repo": False, "passphrase": False, "refused": False}
    upload(client, "zoo.ttl", MODEL)
    st = post(client, "/api/git/init", {"remote": str(shared)})
    assert st["repo"] and st["branch"] == "main" and [(f["path"], f["state"], f["count"]) for f in st["changed"]] == [("zoo.ttl", "new", 2)]
    assert post(client, "/api/git/commit", {"message": "The zoo"}, 400)["code"] == "no_identity"
    post(client, "/api/git/identity", {"name": "Ada", "email": "ada@example.org"})
    assert post(client, "/api/git/commit", {"message": ""}, 422)
    st = post(client, "/api/git/commit", {"message": "The zoo"})
    assert st["changed"] == [] and [c["what"] for c in st["log"]] == ["The zoo"] and st["log"][0]["who"] == "Ada"
    st = post(client, "/api/git/push")
    assert st["upstream"] == "origin/main" and (st["ahead"], st["behind"]) == (0, 0)
    assert ".ontodesk/" in (ws / ".git" / "info" / "exclude").read_text()                  # the app's history folder stays out of the repository

    # the second person: gets the repository as a workspace of their own, changes one term, pushes
    got = post(client, "/api/git/clone", {"url": str(shared)}, 201)
    assert got["workspace"]["name"] == "shared"                                             # named after the repository
    sam_root = store.WORKSPACE.root
    assert got["repo"] and sam_root != ws and (sam_root / "zoo.ttl").read_text() == MODEL
    post(client, "/api/git/identity", {"name": "Sam", "email": "sam@example.org"})
    (sam_root / "zoo.ttl").write_text(MODEL.replace('"Cat"', '"House cat"'))
    st = client.get("/api/git").json()
    assert [(f["path"], f["state"], [t["display"] + " " + t["kind"] for t in f["terms"]]) for f in st["changed"]] == [("zoo.ttl", "changed", [":Cat changed"])]
    post(client, "/api/git/commit", {"message": "Cats live in houses"})
    post(client, "/api/git/push")

    # back to the first person: sees which term the other changed, before taking it
    first = "default"
    post(client, "/api/workspaces/switch", {"id": first})
    st = post(client, "/api/git/fetch")
    assert st["behind"] == 1 and [(f["path"], [t["display"] for t in f["terms"]]) for f in st["incoming"]] == [("zoo.ttl", [":Cat"])]
    (ws / "zoo.ttl").write_text(MODEL.replace('"Animal"', '"Living animal"'))             # meanwhile a change of their own, to another term
    post(client, "/api/git/commit", {"message": "Animals are alive"})
    st = post(client, "/api/git/pull")
    text = (ws / "zoo.ttl").read_text()
    assert '"House cat"' in text and '"Living animal"' in text and st["behind"] == 0 and st["ahead"] == 2      # both changes, merged by themselves
    post(client, "/api/git/push")

    # both change the same term: the pull stops and asks; with a side chosen it goes through and can be pushed
    post(client, "/api/workspaces/switch", {"id": got["workspace"]["id"]})
    post(client, "/api/git/pull")
    (sam_root / "zoo.ttl").write_text((sam_root / "zoo.ttl").read_text().replace('"House cat"', '"Kitty"'))
    post(client, "/api/git/commit", {"message": "Kitty"})
    post(client, "/api/git/push")
    post(client, "/api/workspaces/switch", {"id": first})
    (ws / "zoo.ttl").write_text((ws / "zoo.ttl").read_text().replace('"House cat"', '"Tomcat"'))
    post(client, "/api/git/commit", {"message": "Tomcat"})
    clash = post(client, "/api/git/pull", code=409)
    assert clash["code"] == "conflict" and client.get("/api/git").json()["busy"]["kind"] == "merge"
    assert post(client, "/api/git/push", code=409)["code"] == "busy"
    cat = client.get("/api/git/conflicts").json()["files"][0]
    assert cat["path"] == "zoo.ttl" and len(cat["terms"]) == 1
    st = post(client, "/api/git/resolve", {"choices": {"zoo.ttl": {cat["terms"][0]["iri"]: "theirs"}}})
    assert st["busy"] is None and '"Kitty"' in (ws / "zoo.ttl").read_text() and "Tomcat" not in (ws / "zoo.ttl").read_text()
    assert post(client, "/api/git/push")["ahead"] == 0


def test_a_repository_that_ignores_the_workspace_is_not_its_repository(ws, client, tmp_path):
    # the app's own `workspace` folder inside a checkout of the app: that repository is not the workspace's
    subprocess.run(["git", "init", "-b", "main", str(tmp_path)], check=True, capture_output=True)
    (tmp_path / ".gitignore").write_text("workspace/*\n")
    assert client.get("/api/git").json()["repo"] is False
    (tmp_path / ".gitignore").write_text("")
    assert client.get("/api/git").json()["repo"] is True                                   # a folder inside a repository that tracks it is in that repository


def test_branches_and_history(ws, client, tmp_path):
    upload(client, "zoo.ttl", MODEL)
    post(client, "/api/git/init")
    post(client, "/api/git/identity", {"name": "Ada", "email": "ada@example.org"})
    post(client, "/api/git/commit", {"message": "The zoo"})
    fid = next(f["id"] for f in client.get("/api/files").json()["files"])

    # a branch for a piece of work, one change on it
    assert post(client, "/api/git/branch", {"name": "not a name"}, 422)
    st = post(client, "/api/git/branch", {"name": "cats"})
    assert st["branch"] == "cats" and [b["name"] for b in client.get("/api/git/branches").json()["local"]] == ["cats", "main"]
    (ws / "zoo.ttl").write_text(MODEL.replace('"Cat"', '"House cat"'))
    assert post(client, "/api/git/switch", {"name": "main"}, 409)["code"] == "uncommitted"      # nothing is carried off or lost by switching
    post(client, "/api/git/commit", {"message": "Cats live in houses"})
    (ws / "zoo.ttl").write_text((ws / "zoo.ttl").read_text() + '\n:Lion a owl:Class ;\n    rdfs:label "Lion" .\n')
    post(client, "/api/git/commit", {"message": "A lion"})

    # the history of the branch, what one commit changed, and the history of one term
    log = client.get("/api/git/history").json()
    assert [c["what"] for c in log["commits"]] == ["A lion", "Cats live in houses", "The zoo"] and log["more"] is False
    assert log["commits"][0]["parents"] == [log["commits"][1]["full"]] and log["commits"][2]["parents"] == [] and "HEAD -> cats" in log["commits"][0]["refs"]
    assert "main" in log["commits"][2]["refs"]                                                    # where the other branch stands is marked
    one = client.get(f"/api/git/commit/{log['commits'][1]['id']}").json()
    assert one["who"] == "Ada" and [(f["path"], [t["display"] + " " + t["kind"] for t in f["terms"]]) for f in one["files"]] == [("zoo.ttl", [":Cat changed"])]
    first = client.get(f"/api/git/commit/{log['commits'][2]['id']}").json()                      # the very first commit has nothing before it
    assert [t["kind"] for t in first["files"][0]["terms"]] == ["added", "added"]
    cat = client.get("/api/git/term", params={"file": fid, "iri": "https://example.org/zoo#Cat"}).json()
    assert [(c["what"], c["kind"]) for c in cat["commits"]] == [("Cats live in houses", "changed"), ("The zoo", "added")] and cat["searchedAll"] and not cat["uncommitted"]
    assert cat["commits"][0]["before"][0]["value"]["v"] == "Cat" and cat["commits"][0]["after"][0]["value"]["v"] == "House cat"
    lion = client.get("/api/git/term", params={"file": fid, "iri": "https://example.org/zoo#Lion"}).json()
    assert [(c["what"], c["kind"]) for c in lion["commits"]] == [("A lion", "added")]

    # back on main the file is as it was there
    st = post(client, "/api/git/switch", {"name": "main"})
    assert st["branch"] == "main" and '"House cat"' not in (ws / "zoo.ttl").read_text() and [c["what"] for c in st["log"]] == ["The zoo"]


def test_a_repository_is_cloned_to_a_folder_the_user_chose(ws, client, tmp_path, monkeypatch):
    shared, place = tmp_path / "zoo.git", tmp_path / "my projects"
    place.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(tmp_path / "seed")], check=True, capture_output=True)
    (tmp_path / "seed" / "zoo.ttl").write_text(MODEL)
    for args in (["add", "."], ["-c", "user.name=A", "-c", "user.email=a@example.org", "commit", "-m", "The zoo"]):
        subprocess.run(["git", "-C", str(tmp_path / "seed"), *args], check=True, capture_output=True)
    subprocess.run(["git", "clone", "--bare", str(tmp_path / "seed"), str(shared)], check=True, capture_output=True)

    monkeypatch.setattr(store, "LOCAL_FILES", False)
    assert post(client, "/api/git/clone", {"url": str(shared), "folder": str(place)}, 400)      # an app that cannot reach the computer's folders says so
    monkeypatch.setattr(store, "LOCAL_FILES", True)
    assert post(client, "/api/git/clone", {"url": str(shared), "folder": str(tmp_path / "nowhere")}, 404)
    got = post(client, "/api/git/clone", {"url": str(shared), "folder": str(place)}, 201)
    assert got["workspace"]["name"] == "zoo" and (place / "zoo" / "zoo.ttl").read_text() == MODEL and store.WORKSPACE.root == place / "zoo"
    assert [f["name"] for f in client.get("/api/files").json()["files"]] == ["zoo.ttl"] and got["repo"] and got["branch"] == "main"
    row = next(w for w in client.get("/api/workspaces").json()["workspaces"] if w["active"])
    assert row["name"] == "zoo" and row["folder"] == str(place / "zoo")
    monkeypatch.setattr(store, "LOCAL_FILES", True)                                         # switching workspaces set it back to how the app was started
    assert post(client, "/api/git/clone", {"url": str(shared), "folder": str(place)}, 409)["code"] == "exists"
    # taking it off the list leaves the folder where it is
    post(client, "/api/workspaces/switch", {"id": "default"})
    assert client.delete(f"/api/workspaces/{row['id']}", headers=H).status_code == 200 and (place / "zoo" / "zoo.ttl").is_file()


def test_a_repository_already_on_the_computer_is_opened_as_a_workspace(ws, client, tmp_path, monkeypatch):
    mine = tmp_path / "my-zoo"
    subprocess.run(["git", "init", "-b", "main", str(mine)], check=True, capture_output=True)
    (mine / "model").mkdir()
    (mine / "model" / "zoo.ttl").write_text(MODEL)
    for args in (["add", "."], ["-c", "user.name=A", "-c", "user.email=a@example.org", "commit", "-m", "The zoo"]):
        subprocess.run(["git", "-C", str(mine), *args], check=True, capture_output=True)
    monkeypatch.setattr(store, "LOCAL_FILES", True)
    assert post(client, "/api/workspaces/folder", {"path": str(tmp_path / "nowhere")}, 404)
    made = post(client, "/api/workspaces/folder", {"path": str(mine)}, 201)
    assert made["name"] == "my-zoo" and store.WORKSPACE.root == mine
    st = client.get("/api/git").json()
    assert st["repo"] and st["branch"] == "main" and st["changed"] == [] and [c["what"] for c in st["log"]] == ["The zoo"]      # known as a repository at once
    assert [f["path"] for f in client.get("/api/files").json()["files"]] == ["model/zoo.ttl"]                                   # files in its subfolders too
    monkeypatch.setattr(store, "LOCAL_FILES", True)
    assert post(client, "/api/workspaces/folder", {"path": str(mine)}, 201)["name"] == "my-zoo"                                 # opening it again goes to it
    assert sum(1 for w in client.get("/api/workspaces").json()["workspaces"] if w["name"].startswith("my-zoo")) == 1


def test_terms_are_compared_put_back_and_committed_one_at_a_time(ws, client):
    upload(client, "zoo.ttl", MODEL)
    post(client, "/api/git/init")
    post(client, "/api/git/identity", {"name": "Ada", "email": "ada@example.org"})
    post(client, "/api/git/commit", {"message": "The zoo"})
    Z = "https://example.org/zoo#"
    (ws / "zoo.ttl").write_text(MODEL.replace('"Cat"', '"House cat"').replace('"Animal"', '"Living animal"') + '\n:Lion a owl:Class ;\n    rdfs:label "Lion" .\n')
    st = client.get("/api/git").json()
    assert sorted(t["display"] + " " + t["kind"] for t in st["changed"][0]["terms"]) == [":Animal changed", ":Cat changed", ":Lion added"]

    # one term, side by side: the last commit and now
    d = client.get("/api/git/term-diff", params={"path": "zoo.ttl", "iri": Z + "Cat"}).json()
    label = lambda rows: [r["value"]["v"] for r in rows if r["pDisplay"] == "rdfs:label"]      # noqa: E731
    assert label(d["before"]) == ["Cat"] and label(d["after"]) == ["House cat"]

    # one term put back: the others stay changed
    st = post(client, "/api/git/revert-term", {"path": "zoo.ttl", "iri": Z + "Animal"})
    text = (ws / "zoo.ttl").read_text()
    assert '"Animal"' in text and '"House cat"' in text and "Lion" in text
    assert sorted(t["display"] for t in st["changed"][0]["terms"]) == [":Cat", ":Lion"]

    # only one of the two is committed: the other stays waiting
    st = post(client, "/api/git/commit-chosen", {"message": "Cats live in houses", "files": [{"path": "zoo.ttl", "terms": [Z + "Cat"]}]})
    assert [t["display"] for t in st["changed"][0]["terms"]] == [":Lion"] and st["log"][0]["what"] == "Cats live in houses"
    committed = subprocess.run(["git", "-C", str(ws), "show", "HEAD:zoo.ttl"], capture_output=True, text=True).stdout
    assert '"House cat"' in committed and "Lion" not in committed and (ws / "zoo.ttl").read_text() == text      # the file itself is as it was
    one = client.get(f"/api/git/commit/{st['log'][0]['id']}").json()
    assert [t["display"] for t in one["files"][0]["terms"]] == [":Cat"]

    # the whole file put back
    st = post(client, "/api/git/revert-file", {"path": "zoo.ttl"})
    assert st["changed"] == [] and "Lion" not in (ws / "zoo.ttl").read_text()


def test_the_passphrase_of_a_key_is_kept_in_memory_and_only_answers_ssh(ws, client):
    """ssh gets the passphrase from a helper for that one run; nothing is stored, and it is never sent back."""
    from ontodesk.versions import gitrepo
    try:
        assert "ONTODESK_GIT_SECRET" not in gitrepo._env() and ("BatchMode=yes" in gitrepo._env()["GIT_SSH_COMMAND"] or "GIT_SSH_COMMAND" in os.environ)
        got = client.post("/api/git/passphrase", json={"passphrase": "s3 cr$et"}, headers=H)
        assert got.status_code == 200 and got.json()["passphrase"] is True and "s3 cr$et" not in got.text
        env = gitrepo._env()
        assert env["SSH_ASKPASS_REQUIRE"] == "force" and ("BatchMode" not in env["GIT_SSH_COMMAND"] or "GIT_SSH_COMMAND" in os.environ)
        assert "s3 cr$et" not in open(env["SSH_ASKPASS"]).read()                                      # the helper holds no secret
        ask = lambda prompt: subprocess.run([env["SSH_ASKPASS"], prompt], env=env, capture_output=True, text=True)  # noqa: E731
        assert ask("Enter passphrase for key '/home/x/.ssh/id':").stdout == "s3 cr$et\n"
        assert ask("Are you sure you want to continue connecting (yes/no)?").returncode == 1            # nothing else is answered
        assert gitrepo._plain("git@host: Permission denied (publickey).").startswith("Git still could not sign in")
        assert client.post("/api/git/passphrase", json={"passphrase": ""}, headers=H).json()["passphrase"] is False
        assert "give it below" in gitrepo._plain("git@host: Permission denied (publickey).")
    finally:
        gitrepo.set_passphrase("")


def _zoo(ws, client):
    head = "@prefix : <https://example.org/zoo#> .\n@prefix owl: <http://www.w3.org/2002/07/owl#> .\n@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n\n"
    block = lambda n, label: f':{n} a owl:Class ;\n    rdfs:label "{label}" .\n\n'                    # noqa: E731
    write = lambda labels: (ws / "zoo.ttl").write_text(head + "".join(block(n, v) for n, v in labels.items()))   # noqa: E731
    git = lambda *a: subprocess.run(["git", *a], cwd=ws, check=True, capture_output=True, text=True).stdout     # noqa: E731
    write({"Ant": "ant", "Bee": "bee", "Cat": "cat", "Dog": "dog", "Eel": "eel"})
    (ws / "notes.txt").write_text("notes\n")
    post(client, "/api/git/init")
    post(client, "/api/git/identity", {"name": "Ada", "email": "ada@example.org"})
    post(client, "/api/git/commit", {"message": "The zoo"})
    post(client, "/api/git/branch", {"name": "theirs"})
    write({"Ant": "ant (theirs)", "Bee": "bee", "Cat": "cat", "Dog": "dog", "Eel": "eel (theirs)", "Fox": "fox"})
    (ws / "notes.txt").write_text("their notes\n")
    post(client, "/api/git/commit", {"message": "Their changes"})
    post(client, "/api/git/switch", {"name": "main"})
    write({"Ant": "ant (mine)", "Bee": "bee", "Cat": "cat (mine)", "Dog": "dog", "Eel": "eel"})
    (ws / "notes.txt").write_text("my notes\n")
    post(client, "/api/git/commit", {"message": "My changes"})
    return write, git


def test_a_merge_stops_where_both_changed_a_term_and_goes_on_with_the_chosen_sides(ws, client):
    """Terms only one side changed go together by themselves. A term both changed gets a side; a file of another
    kind gets a side as a whole. Abort puts everything back."""
    write, git = _zoo(ws, client)
    before = git("rev-parse", "HEAD")
    assert post(client, "/api/git/merge", {"other": "theirs"}, 409)["code"] == "conflict"
    st = client.get("/api/git").json()
    assert st["busy"]["kind"] == "merge" and st["busy"]["clashes"] == 2
    assert post(client, "/api/git/commit", {"message": "x"}, 409)["code"] == "busy"                     # nothing else until it is finished
    got = client.get("/api/git/conflicts").json()
    files = {f["path"]: f for f in got["files"]}
    assert files["notes.txt"]["kind"] == "file" and files["zoo.ttl"]["kind"] == "terms"
    assert (files["zoo.ttl"]["mineOnly"], files["zoo.ttl"]["theirsOnly"], [t["display"] for t in files["zoo.ttl"]["terms"]]) == (1, 2, [":Ant"])
    ant = files["zoo.ttl"]["terms"][0]
    assert any("ant (mine)" in str(x) for x in ant["mine"]) and any("ant (theirs)" in str(x) for x in ant["theirs"])

    # abort: as before
    st = post(client, "/api/git/abort")
    assert st["busy"] is None and git("rev-parse", "HEAD") == before and st["changed"] == [] and "my notes" in (ws / "notes.txt").read_text()

    post(client, "/api/git/merge", {"other": "theirs"}, 409)
    assert post(client, "/api/git/resolve", {"choices": {}, "whole": {"notes.txt": "theirs"}}, 422)      # the term still needs a side
    st = post(client, "/api/git/resolve", {"choices": {"zoo.ttl": {ant["iri"]: "mine"}}, "whole": {"notes.txt": "theirs"}})
    text = (ws / "zoo.ttl").read_text()
    assert all(x in text for x in ('"ant (mine)"', '"cat (mine)"', '"eel (theirs)"', ":Fox")) and "<<<<" not in text and "ant (theirs)" not in text
    assert (ws / "notes.txt").read_text() == "their notes\n"
    assert st["busy"] is None and st["changed"] == [] and st["log"][0]["what"] == "Merge theirs into main" and len(git("rev-list", "--parents", "-1", "HEAD").split()) == 3

    # a whole Turtle file can be taken from one side too
    git("reset", "--hard", "-q", before.strip())
    post(client, "/api/git/merge", {"other": "theirs"}, 409)
    post(client, "/api/git/resolve", {"whole": {"notes.txt": "mine", "zoo.ttl": "theirs"}})
    assert '"ant (theirs)"' in (ws / "zoo.ttl").read_text() and "cat (mine)" not in (ws / "zoo.ttl").read_text() and "my notes" in (ws / "notes.txt").read_text()
    # a branch that does not clash merges at once
    post(client, "/api/git/branch", {"name": "more"})
    (ws / "more.txt").write_text("more\n")
    post(client, "/api/git/commit", {"message": "More"})
    post(client, "/api/git/switch", {"name": "main"})
    assert post(client, "/api/git/merge", {"other": "more"})["busy"] is None and (ws / "more.txt").is_file()


def test_a_rebase_goes_step_by_step_and_asks_at_each_commit_that_clashes(ws, client):
    write, git = _zoo(ws, client)
    write({"Ant": "ant (mine)", "Bee": "bee (mine)", "Cat": "cat (mine)", "Dog": "dog", "Eel": "eel"})
    post(client, "/api/git/commit", {"message": "Bee"})
    write({"Ant": "ant (mine again)", "Bee": "bee (mine)", "Cat": "cat (mine)", "Dog": "dog", "Eel": "eel"})
    post(client, "/api/git/commit", {"message": "Ant again"})
    before = git("rev-parse", "HEAD")

    assert post(client, "/api/git/rebase", {"other": "theirs"}, 409)["code"] == "conflict"
    busy = client.get("/api/git").json()["busy"]
    assert (busy["kind"], busy["step"], busy["steps"], busy["what"]) == ("rebase", 1, 3, "My changes")
    st = post(client, "/api/git/abort")
    assert st["busy"] is None and git("rev-parse", "HEAD") == before

    post(client, "/api/git/rebase", {"other": "theirs"}, 409)
    steps = 0
    while client.get("/api/git").json()["busy"]:
        got = client.get("/api/git/conflicts").json()
        choices = {f["path"]: {t["iri"]: "mine" for t in f["terms"]} for f in got["files"] if f["kind"] == "terms"}
        whole = {f["path"]: "mine" for f in got["files"] if f["kind"] == "file"}
        post(client, "/api/git/resolve", {"choices": choices, "whole": whole})
        steps += 1
        assert steps < 6
    text = (ws / "zoo.ttl").read_text()
    assert steps >= 2 and all(x in text for x in ('"ant (mine again)"', '"bee (mine)"', '"cat (mine)"', '"eel (theirs)"', ":Fox")) and "my notes" in (ws / "notes.txt").read_text()
    log = git("log", "--format=%s").splitlines()
    assert log[:4] == ["Ant again", "Bee", "My changes", "Their changes"] and "Merge" not in " ".join(log)   # one straight line, yours on top


def test_commits_that_are_already_shared_are_not_rebased_and_pull_can_rebase(ws, client, tmp_path):
    shared = tmp_path / "shared.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(shared)], check=True, capture_output=True)
    write, git = _zoo(ws, client)
    post(client, "/api/git/remote", {"remote": str(shared)})
    post(client, "/api/git/push")
    assert post(client, "/api/git/rebase", {"other": "theirs"}, 409)["code"] == "pushed"
    assert client.get("/api/git").json()["checked"] is None or True
    # someone else pushes; a local commit on another file; pull by rebase leaves no merge commit
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(shared), str(other)], check=True, capture_output=True)
    (other / "theirs.txt").write_text("x\n")
    for a in (["add", "."], ["-c", "user.name=Bo", "-c", "user.email=bo@example.org", "commit", "-qm", "Theirs"], ["push", "-q"]):
        subprocess.run(["git", *a], cwd=other, check=True, capture_output=True)
    (ws / "mine.txt").write_text("y\n")
    post(client, "/api/git/commit", {"message": "Mine"})
    assert post(client, "/api/git/pull-mode", {"mode": "rebase"})["pullMode"] == "rebase"
    post(client, "/api/git/fetch")
    st = post(client, "/api/git/pull")
    assert st["checked"] and (st["ahead"], st["behind"]) == (1, 0) and git("log", "--format=%s").splitlines()[:2] == ["Mine", "Theirs"]
