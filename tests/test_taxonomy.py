"""The taxonomy: terms under broader terms, moves that cannot close a ring, and proposals from documents and names."""
import io

import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store, taxonomy, vocab, vocab_export
from ontodesk.main import app

H = {"X-OntoDesk": "1"}


@pytest.fixture
def client(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(root), [], str(tmp_path / "state"))
    yield TestClient(app)
    store.configure(None, [], str(tmp_path / "state"))


def _add(client, *names):
    return {n: client.post("/api/vocab/terms", json={"label": n, "definition": f"What {n.lower()} means."}, headers=H).json()["iri"] for n in names}


def test_terms_are_placed_moved_and_cannot_stand_under_themselves(client):
    t = _add(client, "Fee", "Overdue fee", "Lost item fee", "Loan", "Reader")
    assert client.get("/api/taxonomy").json()["placed"] == 0 and len(client.get("/api/taxonomy").json()["loose"]) == 5
    r = client.post("/api/taxonomy/move", json={"iris": [t["Overdue fee"], t["Lost item fee"]], "broader": t["Fee"]}, headers=H).json()
    assert r == {"moved": 2, "refused": []}
    got = client.get("/api/taxonomy").json()
    assert [n["label"] for n in got["roots"]] == ["Fee"] and [c["label"] for c in got["roots"][0]["children"]] == ["Lost item fee", "Overdue fee"]
    assert got["roots"][0]["count"] == 2 and got["placed"] == 3 and got["trees"] == 1 and got["deepest"] == 2 and [x["label"] for x in got["loose"]] == ["Loan", "Reader"]
    # under itself, or under one of its own narrower terms: refused, with the reason
    r = client.post("/api/taxonomy/move", json={"iris": [t["Fee"]], "broader": t["Overdue fee"]}, headers=H).json()
    assert r["moved"] == 0 and "its own narrower terms" in r["refused"][0]["why"]
    assert client.post("/api/taxonomy/move", json={"iris": [t["Fee"]], "broader": t["Fee"]}, headers=H).json()["moved"] == 0
    # back to the top; the file holds plain SKOS
    assert client.post("/api/taxonomy/move", json={"iris": [t["Lost item fee"]], "broader": None}, headers=H).json()["moved"] == 1
    text = (store.WORKSPACE.root / "vocabulary.ttl").read_text()
    assert text.count("skos:broader :Fee") == 1 and "skos:narrower" not in text
    assert client.post("/api/taxonomy/move", json={"iris": [t["Loan"]], "broader": "https://example.org/vocabulary/Nothing"}, headers=H).status_code == 404


def test_a_deleted_term_hands_its_narrower_terms_up_and_a_merge_keeps_the_tree(client):
    t = _add(client, "Charge", "Fee", "Overdue fee", "Late fee")
    taxonomy.move([t["Fee"]], t["Charge"])
    taxonomy.move([t["Overdue fee"], t["Late fee"]], t["Fee"])
    vocab.merge(t["Overdue fee"], [t["Late fee"]])
    assert [c["label"] for c in taxonomy.tree()["roots"][0]["children"][0]["children"]] == ["Overdue fee"]
    vocab.remove([t["Fee"]])
    got = taxonomy.tree()
    assert [n["label"] for n in got["roots"]] == ["Charge"] and [c["label"] for c in got["roots"][0]["children"]] == ["Overdue fee"]
    vocab.merge(t["Charge"], [t["Overdue fee"]])                                   # a term merged with its own broader term stands under nothing
    assert taxonomy.tree()["placed"] == 0


def test_proposals_come_from_documents_and_names_and_one_turned_down_is_not_made_again(client):
    t = _add(client, "Fee", "Overdue fee", "Katalog", "Zettelkatalog", "Holder", "Holder of a pass", "Reminder", "Notice", "Pass")
    taxonomy.hint([("Reminder", "Notice"), ("Reminder", "Reminder"), ("Nothing", "Fee")])
    got = {p["childLabel"]: p for p in client.get("/api/taxonomy/proposals").json()["proposals"]}
    assert got["Reminder"]["parentLabel"] == "Notice" and got["Reminder"]["kind"] == "document" and "document says" in got["Reminder"]["why"]
    assert got["Overdue fee"]["parentLabel"] == "Fee" and got["Zettelkatalog"]["parentLabel"] == "Katalog" and got["Holder of a pass"]["parentLabel"] == "Holder"
    assert set(got) == {"Reminder", "Overdue fee", "Zettelkatalog", "Holder of a pass"} and list(got)[0] == "Reminder"      # what a document said comes first
    assert client.get("/api/taxonomy").json()["proposals"] == 4
    assert client.post("/api/taxonomy/accept", json={"pairs": [{"child": t["Overdue fee"], "parent": t["Fee"]}, {"child": t["Reminder"], "parent": t["Notice"]}]}, headers=H).json()["moved"] == 2
    assert client.post("/api/taxonomy/dismiss", json={"pairs": [{"child": t["Zettelkatalog"], "parent": t["Katalog"]}]}, headers=H).json() == {"dismissed": 1}
    left = [p["childLabel"] for p in client.get("/api/taxonomy/proposals").json()["proposals"]]
    assert left == ["Holder of a pass"]                                           # taken ones are placed, the one turned down is not proposed again
    assert "A kind of" not in (store.WORKSPACE.root / "vocabulary.ttl").read_text()      # the hint has done its work
    assert all(not x["suggested"] for x in vocab.listing()["terms"])              # a note about the tree does not make a term "suggested"


def test_a_skos_file_brings_its_tree_and_the_export_shows_it(client):
    skos = b"""@prefix skos: <http://www.w3.org/2004/02/skos/core#> . @prefix : <http://example.org/lib#> .
    :Fee a skos:Concept ; skos:prefLabel "Fee"@en . :Overdue a skos:Concept ; skos:prefLabel "Overdue fee"@en ; skos:broader :Fee .
    :Daily a skos:Concept ; skos:prefLabel "Daily overdue fee"@en ; skos:broader :Overdue ."""
    read = client.post("/api/vocab/import/read", files={"file": ("lib.ttl", skos, "text/turtle")}, headers=H).json()
    r = client.post("/api/vocab/import", json={"terms": read["terms"]}, headers=H).json()
    assert r["added"] == 3 and r["placed"] == 2
    assert [x["path"] for x in taxonomy.outline()] == ["Fee", "Fee > Overdue fee", "Fee > Overdue fee > Daily overdue fee"]
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.load_workbook(io.BytesIO(vocab_export.workbook()))
    assert "Trees" in wb.sheetnames
    rows = [[c for c in r] for r in wb["Trees"].iter_rows(values_only=True)]
    assert rows[0][:3] == ["Level 1", "Level 2", "Level 3"] and rows[2][:3] == [None, "Overdue fee", None] and rows[3][2] == "Daily overdue fee"
    terms = [[c for c in r] for r in wb["Terms"].iter_rows(values_only=True)]
    at = terms[0].index("Broader term")
    assert {r[0]: r[at] for r in terms[1:]} == {"Fee": None, "Overdue fee": "Fee", "Daily overdue fee": "Overdue fee"}


def test_an_export_of_some_terms_keeps_its_trees_whole_and_a_changed_broader_term_comes_back(client):
    openpyxl = pytest.importorskip("openpyxl")
    t = _add(client, "Charge", "Fee", "Overdue fee", "Daily overdue fee", "Loan", "Reader")
    taxonomy.move([t["Fee"]], t["Charge"])
    taxonomy.move([t["Overdue fee"]], t["Fee"])
    taxonomy.move([t["Daily overdue fee"]], t["Overdue fee"])
    # two terms alone: the tree is cut where the file ends; with their broader terms: whole
    alone = openpyxl.load_workbook(io.BytesIO(vocab_export.build("xlsx", [t["Daily overdue fee"], t["Loan"]])[1]))
    assert [r[0] for r in alone["Terms"].iter_rows(min_row=2, values_only=True)] == ["Daily overdue fee", "Loan"]
    assert [list(r)[:1] for r in alone["Trees"].iter_rows(min_row=2, values_only=True)] == [["Daily overdue fee"]]
    whole = openpyxl.load_workbook(io.BytesIO(vocab_export.build("xlsx", [t["Daily overdue fee"], t["Loan"]], True)[1]))
    assert sorted(r[0] for r in whole["Terms"].iter_rows(min_row=2, values_only=True)) == ["Charge", "Daily overdue fee", "Fee", "Loan", "Overdue fee"]
    assert [next(c for c in r[:4] if c) for r in whole["Trees"].iter_rows(min_row=2, values_only=True)] == ["Charge", "Fee", "Overdue fee", "Daily overdue fee"]
    # SKOS for other tools: the chosen terms, the tree said both ways, its top named; the file in the workspace stays as it is
    text = client.post("/api/vocab/export", json={"kind": "ttl", "iris": [t["Overdue fee"]], "broader": True}, headers=H).text
    assert "skos:hasTopConcept :Charge" in text and ":Charge" in text and "skos:narrower :Fee" in text and "skos:topConceptOf" in text
    assert ":Loan" not in text and ":DailyOverdueFee" not in text
    assert "skos:narrower" not in (store.WORKSPACE.root / "vocabulary.ttl").read_text()
    # the workbook comes back with two terms moved, one emptied, one under a name that is no term, one that would close a ring
    wb = openpyxl.load_workbook(io.BytesIO(vocab_export.workbook()))
    ws = wb["Terms"]
    head = [c.value for c in ws[1]]
    col = head.index("Broader term") + 1
    row = {r[0].value: r[0].row for r in ws.iter_rows(min_row=2)}
    ws.cell(row=row["Loan"], column=col, value="Charge")
    ws.cell(row=row["Daily overdue fee"], column=col).value = None
    ws.cell(row=row["Reader"], column=col, value="Nobody")
    ws.cell(row=row["Charge"], column=col, value="Overdue fee")
    out = io.BytesIO()
    wb.save(out)
    got = vocab_export.compare("vocabulary.xlsx", out.getvalue())
    moves = {c["name"]: c["fields"]["broader"] for c in got["changed"]}
    assert moves == {"Loan": ["", "Charge"], "Daily overdue fee": ["Overdue fee", ""], "Charge": ["", "Overdue fee"]}
    assert any("Nobody" in p and "stays where it is" in p for p in got["problems"])
    r = client.post("/api/vocab/reimport", json={"new": [], "changed": got["changed"]}, headers=H).json()
    assert [x["name"] for x in r["refused"]] == ["Charge"] and "its own narrower terms" in r["refused"][0]["why"]
    paths = {x["label"]: x["path"] for x in taxonomy.outline()}
    assert paths["Loan"] == "Charge > Loan" and "Daily overdue fee" not in paths and paths["Overdue fee"] == "Charge > Fee > Overdue fee"


def test_clearing_takes_every_term_and_tree_out_and_keeps_a_copy(tmp_path):
    from fastapi.testclient import TestClient
    from ontodesk.core import store, vocab
    from ontodesk.main import app, start_up
    start_up(tmp_path / "reading-rooms", state_dir=str(tmp_path / "state"))
    c = TestClient(app)
    H = {"X-OntoDesk": "1"}
    fee = c.post("/api/vocab/terms", json={"label": "Fee", "definition": "A sum a reader owes."}, headers=H).json()
    late = c.post("/api/vocab/terms", json={"label": "Overdue fee", "definition": "A fee for a late return."}, headers=H).json()
    c.post("/api/taxonomy/move", json={"iris": [late["iri"]], "broader": fee["iri"]}, headers=H)
    ns = vocab.namespace()
    assert c.get("/api/taxonomy").json()["placed"] == 2                 # the term and the one above it
    r = c.post("/api/vocab/clear", json={}, headers=H).json()
    assert r["removed"] == 2 and r["kept"].startswith(".ontodesk/trash/vocabulary-")
    assert c.get("/api/vocab").json()["terms"] == [] and c.get("/api/taxonomy").json()["placed"] == 0
    assert "Overdue fee" in (store.WORKSPACE.root / r["kept"]).read_text() and vocab.namespace() == ns      # the copy holds what was there; the address for terms stays
    assert c.post("/api/vocab/clear", json={}, headers=H).json() == {"removed": 0, "kept": None}             # nothing there: nothing happens
    assert c.post("/api/vocab/clear", json={}).status_code in (400, 403)
