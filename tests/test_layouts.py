"""The places of the nodes of a graph are kept per view, so a file opens in the shape it was left in."""

from fastapi.testclient import TestClient
import pytest

from ontodesk.core import layouts, store
from ontodesk.main import app, start_up

H = {"X-OntoDesk": "1"}


TTL = "@prefix : <https://example.org/library#> .\n:Loan a :Thing .\n"


@pytest.fixture
def client(tmp_path):
    start_up(tmp_path / "reading-rooms", state_dir=str(tmp_path / "state"))
    return TestClient(app)


@pytest.fixture
def ids(client):
    for name in ("loans.ttl", "fees.ttl"):
        assert client.post("/api/files", files={"file": (name, TTL.encode(), "text/turtle")}, headers=H).status_code == 201
    listed = {f["name"]: f["id"] for f in client.get("/api/files").json()["files"]}
    return listed["loans.ttl"], listed["fees.ttl"]


def test_places_are_kept_per_view_and_added_to(client, ids):
    a, b = ids
    assert client.get(f"/api/layout?files={a}").json() == {"positions": {}}
    r = client.put("/api/layout", json={"files": [a], "positions": {"https://example.org/library#Loan": [10.26, -4], "https://example.org/library#Fee": [0, 0]}}, headers=H)
    assert r.status_code == 200 and r.json()["kept"] == 2
    # a later save of other nodes (a part of the graph shown) leaves the first ones in place
    client.put("/api/layout", json={"files": [a], "positions": {"https://example.org/library#Shelf": [5, 5], "https://example.org/library#Fee": [1, 2]}}, headers=H)
    got = client.get(f"/api/layout?files={a}").json()["positions"]
    assert got == {"https://example.org/library#Loan": [10.3, -4.0], "https://example.org/library#Fee": [1.0, 2.0], "https://example.org/library#Shelf": [5.0, 5.0]}
    assert client.get(f"/api/layout?files={b}").json() == {"positions": {}}           # another view has its own
    assert client.get(f"/api/layout?files={b},{a}").json() == {"positions": {}}


def test_forgetting_and_what_is_refused(client, ids):
    a, b = ids
    client.put("/api/layout", json={"files": [a], "positions": {"n": [1, 2]}}, headers=H)
    assert client.put("/api/layout", json={"files": [a], "positions": {"n": [1, 2]}}).status_code in (400, 403)      # not from another page
    assert client.delete(f"/api/layout?files={a}", headers=H).status_code == 204
    assert client.get(f"/api/layout?files={a}").json() == {"positions": {}}
    # a place that is no place is left out; the record stays readable
    layouts.write([a], {"good": [1, 2], "far": [1e12, 0], "short": [1]})
    assert layouts.read([a]) == {"good": [1.0, 2.0]}


def test_a_broken_record_only_means_a_fresh_layout(client, ids):
    a, b = ids
    layouts.write([a], {"n": [1, 2]})
    path = next((store.WORKSPACE.root / ".ontodesk" / "layouts").glob("*.json"))
    path.write_text("{ not json")
    assert layouts.read([a]) == {}
