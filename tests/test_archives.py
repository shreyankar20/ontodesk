"""A zip of documents is looked through, folders and inner zips included, and its readable files are read for terms."""

import io
import zipfile

from fastapi.testclient import TestClient
import pytest

from ontodesk.core import archives, readings
from ontodesk.main import app, start_up

H = {"X-OntoDesk": "1"}
RULES = "Reading room rules\n\nAn overdue fee is a charge for returning a volume late.\nA day pass is a pass valid for one day.\n"
LOANS = "Loans\n\nAn interlibrary loan is a loan from another library.\n"


def zipped(files: dict, password: bool = False) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


@pytest.fixture
def client(tmp_path):
    start_up(tmp_path / "reading-rooms", state_dir=str(tmp_path / "state"))
    return TestClient(app)


def archive() -> bytes:
    inner = zipped({"older/loans.txt": LOANS, "picture.png": b"\x89PNG not read"})
    return zipped({
        "rules/reading room.txt": RULES,
        "rules/sub/empty.txt": "",
        "notes/shelf plan.dwg": b"a drawing",
        "__MACOSX/rules/._reading room.txt": b"system",
        "rules/.DS_Store": b"system",
        "rules/~$reading room.docx": b"a lock file",
        "from the branch.zip": inner,
    })


def test_what_an_archive_holds():
    found = archives.look(io.BytesIO(archive()), "library.zip", readings.KINDS)
    assert found["names"] == ["rules/reading room.txt", "from the branch.zip/older/loans.txt"] and found["files"] == 2 and found["folders"] == 2
    assert {x["name"]: x["why"] for x in found["leftOut"]} == {
        "rules/sub/empty.txt": "empty", "notes/shelf plan.dwg": "this kind of file is not read",
        "from the branch.zip/picture.png": "this kind of file is not read"}      # system files are passed over in silence


def test_a_zip_is_read_like_the_files_in_it(client):
    look = client.post("/api/readings/look", files={"file": ("library.zip", archive(), "application/zip")}, headers=H).json()
    assert look["files"] == 2 and look["leftOutCount"] == 3 and look["most"] == readings.MAX_FILES
    r = client.post("/api/readings?plain=true", files=[("files", ("library.zip", archive(), "application/zip")), ("files", ("fees.txt", b"Fees\n\nA lost item fee is a fee for a volume that is not returned.\n", "text/plain"))], headers=H)
    assert r.status_code == 202, r.text
    st = r.json()
    assert sorted(f["name"] for f in st["files"]) == ["fees.txt", "from the branch.zip/older/loans.txt", "rules/reading room.txt"]      # a name tells the folder it lay in
    assert {x["name"] for x in st["leftOutFiles"]} == {"rules/sub/empty.txt", "notes/shelf plan.dwg", "from the branch.zip/picture.png"}
    for _ in range(200):
        st = client.get("/api/readings").json()
        if not st["running"]:
            break
        __import__("time").sleep(0.1)
    assert st["status"] == "done" and all(f["state"] == "read" for f in st["files"])
    terms = {t["name"].lower(): t for t in client.get("/api/readings/result").json()["terms"]}
    assert "overdue fee" in terms and "interlibrary loan" in terms and "lost item fee" in terms
    assert "rules/reading room.txt" in terms["overdue fee"]["files"]


def test_archives_that_are_refused_or_hold_nothing(client):
    post = lambda data, name="library.zip": client.post("/api/readings?plain=true", files={"files": (name, data, "application/zip")}, headers=H)      # noqa: E731
    assert post(b"this is no zip").status_code == 422 and "damaged" in post(b"this is no zip").json()["detail"]
    r = post(zipped({"plan.dwg": b"x", "photo.jpg": b"y"}))
    assert r.status_code == 422 and "2 files left out" in r.json()["detail"]
    assert client.post("/api/readings/look", files={"file": ("rules.txt", b"text", "text/plain")}, headers=H).status_code == 415


def test_what_an_archive_says_about_itself_is_checked(monkeypatch):
    # a name that points out of the folder is only ever a name to show
    found = archives.look(io.BytesIO(zipped({"../../outside.txt": RULES, "C:\\\\temp\\\\in.txt": RULES})), "odd.zip", readings.KINDS)
    assert all(not n.startswith(("/", "..")) and ".." not in n.split("/") for n in found["names"]) and found["files"] == 2
    # a file larger than allowed is left out; one that is larger than it says is not read
    monkeypatch.setattr(archives, "MAX_FILE", 50)
    big = archives.look(io.BytesIO(zipped({"long.txt": "x" * 500, "short.txt": "A fee is a charge."})), "big.zip", readings.KINDS)
    assert big["names"] == ["short.txt"] and big["leftOut"][0]["why"].startswith("larger than")
    # zips nested deeper than is opened are named, not opened
    deep = zipped({"a.zip": zipped({"b.zip": zipped({"c.zip": zipped({"d.txt": RULES})})})})
    monkeypatch.setattr(archives, "MAX_FILE", 20 * 1024 * 1024)
    got = archives.look(io.BytesIO(deep), "deep.zip", readings.KINDS)
    assert got["files"] == 0 and "not opened" in got["leftOut"][0]["why"]
    # more entries than a folder of documents has
    monkeypatch.setattr(archives, "MAX_ENTRIES", 3)
    with pytest.raises(Exception) as err:
        archives.look(io.BytesIO(zipped({f"n{i}.txt": "x" for i in range(5)})), "many.zip", readings.KINDS)
    assert "more than" in str(getattr(err.value, "detail", err.value))
