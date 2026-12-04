"""The vocabulary: terms in one SKOS file, their status, duplicates, and bringing terms in."""
import io

import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store
from ontodesk.main import app

H = {"X-OntoDesk": "1"}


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


def post(client, path, body, code=200):
    r = client.post(path, json=body, headers=H)
    assert r.status_code == code, r.text
    return r.json()


def test_terms_live_in_one_skos_file_and_a_change_touches_only_that_term(ws, client):
    assert client.get("/api/vocab").json()["terms"] == [] and not (ws / "vocabulary.ttl").exists()
    assert post(client, "/api/vocab/terms", {"label": "  "}, 422)["code"] == "bad_request"
    loan = post(client, "/api/vocab/terms", {"label": "Loan", "definition": "A member borrowing one item for a period.", "alt": ["Lending", "loan"], "source": "Lending policy, section 2",
                                             "namespace": "https://example.org/library/terms"}, 201)
    assert loan["iri"] == "https://example.org/library/terms/Loan" and loan["status"] == "draft" and loan["alt"] == ["Lending"]      # its own name is no other name
    fee = post(client, "/api/vocab/terms", {"label": "Overdue fee"}, 201)
    assert fee["iri"].endswith("/OverdueFee")
    assert post(client, "/api/vocab/terms", {"label": "loan"}, 409)["code"] == "exists"
    text = (ws / "vocabulary.ttl").read_text()
    assert "@prefix : <https://example.org/library/terms/> ." in text and "a skos:ConceptScheme" in text
    assert ':Loan a skos:Concept ;' in text and 'skos:prefLabel "Loan"@en' in text and 'vs:term_status "draft"' in text and 'skos:altLabel "Lending"@en' in text

    # a statement the app does not manage stays, and a change to one term leaves the other term's lines alone
    (ws / "vocabulary.ttl").write_text(text.replace(':OverdueFee a skos:Concept ;', ':OverdueFee a skos:Concept ;\n    skos:broader :Loan ;'))
    before = (ws / "vocabulary.ttl").read_text()
    r = client.put("/api/vocab/terms", json={"iri": fee["iri"], "definition": "Charge for returning an item late.", "status": "reviewed"}, headers=H)
    assert r.status_code == 200 and r.json()["status"] == "reviewed" and r.json()["broader"] == [loan["iri"]]
    after = (ws / "vocabulary.ttl").read_text()
    assert "skos:broader :Loan" in after
    block = lambda t, name: next(b for b in t.split("\n\n") if b.startswith(name + " "))            # noqa: E731
    assert block(before, ":Loan") == block(after, ":Loan") and block(before, ":OverdueFee") != block(after, ":OverdueFee")

    got = client.get("/api/vocab").json()
    assert [t["label"] for t in got["terms"]] == ["Loan", "Overdue fee"] and got["counts"] == {"draft": 1, "reviewed": 1, "approved": 0} and got["undefined"] == 0
    assert post(client, "/api/vocab/status", {"iris": [loan["iri"], fee["iri"]], "status": "approved"})["changed"] == 2
    assert post(client, "/api/vocab/status", {"iris": [loan["iri"]], "status": "finished"}, 422)
    # removing a term also removes what pointed at it
    assert post(client, "/api/vocab/remove", {"iris": [loan["iri"]]})["removed"] == 1
    left = client.get("/api/vocab").json()["terms"]
    assert [t["label"] for t in left] == ["Overdue fee"] and left[0]["broader"] == [] and left[0]["status"] == "approved"
    # the file is an ordinary Turtle file of the workspace
    assert any(f["name"] == "vocabulary.ttl" for f in client.get("/api/files").json()["files"])


def test_the_same_term_twice_is_found_and_merged(ws, client):
    a = post(client, "/api/vocab/terms", {"label": "Overdue fee", "source": "Policy"}, 201)
    b = post(client, "/api/vocab/terms", {"label": "Late fee", "definition": "Charge for a late return.", "alt": ["overdue-fee"]}, 201)
    c = post(client, "/api/vocab/terms", {"label": "Reservation"}, 201)
    d = post(client, "/api/vocab/terms", {"label": "Reservations"}, 201)
    post(client, "/api/vocab/terms", {"label": "Member"}, 201)
    groups = client.get("/api/vocab/duplicates").json()["groups"]
    assert [sorted(t["label"] for t in g["terms"]) for g in groups] == [["Late fee", "Overdue fee"], ["Reservation", "Reservations"]]
    assert "another name" in groups[0]["why"] and "letter or two" in groups[1]["why"]
    kept = post(client, "/api/vocab/merge", {"keep": a["iri"], "drop": [b["iri"]]})
    assert kept["label"] == "Overdue fee" and kept["alt"] == ["Late fee"] and kept["definition"] == "Charge for a late return." and kept["source"] == "Policy"
    post(client, "/api/vocab/merge", {"keep": c["iri"], "drop": [d["iri"]]})
    assert client.get("/api/vocab/duplicates").json()["groups"] == []
    assert sorted(t["label"] for t in client.get("/api/vocab").json()["terms"]) == ["Member", "Overdue fee", "Reservation"]


def test_terms_come_in_from_a_spreadsheet_a_skos_file_and_glossary_text(ws, client):
    sheet = "Term;Description;Synonyms;Reference\nLoan;A member borrowing one item;Lending, Borrowing;Policy 2\nRenewal;Extending a loan;;\n;;;\n"
    r = client.post("/api/vocab/import/read", files={"file": ("glossary.csv", sheet.encode(), "text/csv")}, headers=H).json()
    assert r["kind"] == "table" and r["guess"] == {"label": "Term", "definition": "Description", "alt": "Synonyms", "source": "Reference"} and len(r["rows"]) == 2
    terms = [{"label": x[r["guess"]["label"]], "definition": x[r["guess"]["definition"]], "alt": x[r["guess"]["alt"]], "source": x[r["guess"]["source"]]} for x in r["rows"]]
    assert post(client, "/api/vocab/import", {"terms": terms, "namespace": "https://example.org/terms/"}, 201) == {"added": 2, "skipped": 0}
    loan = next(t for t in client.get("/api/vocab").json()["terms"] if t["label"] == "Loan")
    assert loan["alt"] == ["Borrowing", "Lending"] and loan["source"] == "Policy 2" and loan["status"] == "draft"

    skos = '@prefix skos: <http://www.w3.org/2004/02/skos/core#> .\n<http://x/a> a skos:Concept ; skos:prefLabel "Member"@en ; skos:definition "A person allowed to borrow."@en ; skos:altLabel "Patron"@en .\n<http://x/b> a skos:Concept ; skos:prefLabel "Loan"@en .\n'
    r = client.post("/api/vocab/import/read", files={"file": ("other.ttl", skos.encode(), "text/turtle")}, headers=H).json()
    assert r["kind"] == "terms" and sorted(t["label"] for t in r["terms"]) == ["Loan", "Member"]
    assert post(client, "/api/vocab/import", {"terms": r["terms"]}, 201) == {"added": 1, "skipped": 1}          # Loan is there already

    text = "Glossary\n\nOverdue fee: a charge for returning an item late.\n- Reservation – asking for an item that is out on loan\nA guest pass means a card for one day.\nThis line is not a glossary line\n"
    r = post(client, "/api/vocab/import/text", {"text": text})
    assert [(t["label"], t["definition"][:8]) for t in r["terms"]] == [("Overdue fee", "a charge"), ("Reservation", "asking f"), ("A guest pass", "a card f")]
    assert post(client, "/api/vocab/import", {"terms": r["terms"], "source": "Lending policy"}, 201)["added"] == 3
    got = client.get("/api/vocab").json()
    assert len(got["terms"]) == 6 and all(t["status"] == "draft" for t in got["terms"])
    assert next(t for t in got["terms"] if t["label"] == "Reservation")["source"] == "Lending policy"
    assert post(client, "/api/vocab/import/text", {"text": "nothing here"}, 422)["code"] == "empty"

    pytest.importorskip("openpyxl")
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.append(["Name", "Meaning"])
    wb.active.append(["Branch", "A place where items are lent"])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/vocab/import/read", files={"file": ("terms.xlsx", buf.getvalue(), "application/octet-stream")}, headers=H).json()
    assert r["guess"] == {"label": "Name", "definition": "Meaning"} and r["rows"] == [{"Name": "Branch", "Meaning": "A place where items are lent"}]


def test_a_sheet_without_telling_headers_is_read_by_what_its_columns_hold(ws, client):
    """A column that repeats one code is not the names; the short, different, wordy column is, and the long text is the definition."""
    rows = ["Control;Step;Text;Owner"] + [f"C-23;{name};{name} is the step in which the invoice is {verb} by the responsible team before posting;Finance"
                                          for name, verb in (("Capture", "captured"), ("Coding", "coded"), ("Approval", "approved"), ("Posting", "posted"), ("Payment run", "paid"))]
    r = client.post("/api/vocab/import/read", files={"file": ("steps.csv", "\n".join(rows).encode(), "text/csv")}, headers=H).json()
    assert r["guess"]["label"] == "Step" and r["guess"]["definition"] == "Text"
    assert r["facts"]["Control"]["distinct"] == 1 and r["facts"]["Step"]["distinct"] == 5 and r["facts"]["Step"]["sample"][0] == "Capture"


def test_a_table_of_records_is_not_taken_for_a_list_of_terms(ws, client):
    """No column of names with definitions: the terms are the column names, and a column of people is never the names."""
    people = ["ada.lovelace@example.org", "Grace Hopper", "Alan T Kay", "Linus / Margaret Hamilton", "bo@example.org", "Edsger Dijkstra"]
    rows = ["Control ID;Division;System;Contact;Frequency"] + [f"C-23;{'Retail' if i % 2 else 'Wholesale'};SYS-{i % 3};{people[i % 6]};{'Daily' if i % 2 else 'Weekly'}" for i in range(30)]
    r = client.post("/api/vocab/import/read", files={"file": ("controls.csv", "\n".join(rows).encode(), "text/csv")}, headers=H).json()
    assert r["looks"] == "records" and r["guess"] == {} and r["facts"]["Contact"]["people"] is True and r["facts"]["Division"]["people"] is False
    # the earlier sheet, with a name and a long text per row, is still read as a list of terms
    rows = ["Control;Step;Text"] + [f"C-23;{n};{n} is the step in which the invoice is handled by the responsible team before posting" for n in ("Capture", "Coding", "Approval", "Posting", "Payment run")]
    assert client.post("/api/vocab/import/read", files={"file": ("steps.csv", "\n".join(rows).encode(), "text/csv")}, headers=H).json()["looks"] == "glossary"
