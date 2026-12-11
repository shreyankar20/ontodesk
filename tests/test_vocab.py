"""The vocabulary: terms in one SKOS file, their status, duplicates, and bringing terms in."""
import io

import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store, vocab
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
    assert [(t["label"], t["definition"][:8]) for t in r["terms"]] == [("Overdue fee", "A charge"), ("Reservation", "Asking f"), ("Guest pass", "A card f")]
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


def test_a_status_has_conditions_and_says_who_set_it_and_when(ws, client):
    post(client, "/api/vocab/terms", {"label": "Loan", "definition": "The lending of one item for a period."}, 201)
    post(client, "/api/vocab/terms", {"label": "Fee"}, 201)
    post(client, "/api/vocab/terms", {"label": "Late fee", "definition": "A charge for a late return."}, 201)
    post(client, "/api/vocab/terms", {"label": "Late fees", "definition": "Charges for late returns."}, 201)
    got = client.get("/api/vocab").json()
    by = {t["label"]: t for t in got["terms"]}
    assert [t["label"] for t in got["terms"] if t["duplicate"]] == ["Late fee", "Late fees"] and got["sources"] == []
    # reviewed needs a definition; approved also needs the term not to look like another one
    r = post(client, "/api/vocab/status", {"iris": [t["iri"] for t in got["terms"]], "status": "approved"})
    assert r["changed"] == 1 and sorted((x["label"], x["why"][:22]) for x in r["refused"]) == [("Fee", "it has no definition"), ("Late fee", "it may be the same as "), ("Late fees", "it may be the same as ")]
    r = post(client, "/api/vocab/status", {"iris": [by["Late fee"]["iri"], by["Fee"]["iri"]], "status": "reviewed"})
    assert r["changed"] == 1 and [x["label"] for x in r["refused"]] == ["Fee"]
    loan = next(t for t in client.get("/api/vocab").json()["terms"] if t["label"] == "Loan")
    assert loan["status"] == "approved" and loan["note"].startswith("Approved") and " on 20" in loan["note"]
    r = client.put("/api/vocab/terms", json={"iri": by["Fee"]["iri"], "status": "reviewed"}, headers=H)
    assert r.status_code == 422 and r.json()["code"] == "not_ready" and "no definition" in r.json()["detail"]
    # an approved term that is changed is reviewed again; a source alone does not change what was agreed
    same = client.put("/api/vocab/terms", json={"iri": loan["iri"], "source": "Lending policy"}, headers=H).json()
    assert same["status"] == "approved" and same["moved"] == ""
    moved = client.put("/api/vocab/terms", json={"iri": loan["iri"], "definition": "The lending of an item."}, headers=H).json()
    assert moved["status"] == "reviewed" and moved["moved"] == "Changed after it was approved" and "Changed after it was approved" in moved["note"]
    assert "skos:changeNote" in (ws / "vocabulary.ttl").read_text() and client.get("/api/vocab").json()["sources"] == ["Lending policy"]
    # anything can go back to draft
    assert post(client, "/api/vocab/status", {"iris": [loan["iri"]], "status": "draft"}) == {"changed": 1, "refused": []}


def test_the_vocabulary_goes_out_as_a_workbook_and_comes_back_with_what_was_changed(ws, client, tmp_path):
    import io
    openpyxl = pytest.importorskip("openpyxl")
    (ws / "library.ttl").write_text('@prefix ex: <https://example.org/library#> . @prefix owl: <http://www.w3.org/2002/07/owl#> . @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n'
                                    'ex:Loan a owl:Class ; rdfs:label "Loan"@en .\nex:overdueFee a owl:DatatypeProperty .\n')
    for label, definition, alt in (("Loan", "The lending of one item for a period.", []), ("Overdue fee", "A charge for a late return.", ["Late fee"]), ("Branch", "", [])):
        post(client, "/api/vocab/terms", {"label": label, "definition": definition, "alt": alt}, 201)
    terms = {t["label"]: t for t in client.get("/api/vocab").json()["terms"]}
    post(client, "/api/vocab/status", {"iris": [terms["Loan"]["iri"]], "status": "approved"})

    r = client.post("/api/vocab/export", json={"kind": "xlsx"})
    assert r.status_code == 200 and 'filename="vocabulary.xlsx"' in r.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Terms", "Open items", "Read me"]
    rows = [[c.value or "" for c in row] for row in wb["Terms"].iter_rows()]
    head, by = rows[0], {row[0]: dict(zip(rows[0], row)) for row in rows[1:]}
    assert head[0] == "Name" and head[-1] == "Address" and set(by) == {"Branch", "Loan", "Overdue fee"}
    assert by["Loan"]["Status"] == "approved" and by["Loan"]["Status set"].startswith("Approved") and by["Overdue fee"]["Also called"] == "Late fee"
    # the ontology beside it: the class and the property that carry the same name
    assert by["Loan"]["Ontology kind"] == "class" and by["Loan"]["Ontology term"] == "https://example.org/library#Loan" and by["Loan"]["Ontology file"] == "library.ttl" and by["Loan"]["Linked by"] == "the same name"
    assert by["Overdue fee"]["Ontology kind"] == "data property" and by["Branch"]["Ontology term"] == ""
    assert [[c.value for c in row] for row in wb["Open items"].iter_rows(min_row=2)] == [["Branch", "No definition", terms["Branch"]["iri"]]]
    # some terms only, as CSV; and the vocabulary as it is kept
    part = client.post("/api/vocab/export", json={"kind": "csv", "iris": [terms["Loan"]["iri"]]}).content.decode("utf-8-sig").splitlines()
    assert len(part) == 2 and part[1].startswith("Loan,The lending of one item")
    assert b"skos:Concept" in client.post("/api/vocab/export", json={"kind": "ttl"}).content
    store.LOCAL_FILES = True
    try:
        saved = post(client, "/api/vocab/export/save", {"kind": "xlsx", "folder": str(tmp_path)})
        assert saved["name"] == "vocabulary.xlsx" and (tmp_path / "vocabulary.xlsx").is_file()
        assert client.post("/api/vocab/export/save", json={"kind": "xlsx", "folder": str(tmp_path)}, headers=H).status_code == 409      # not over a file that is there
    finally:
        store.LOCAL_FILES = False

    # someone changes the workbook: a definition, a name, a status, and adds a row
    sheet = wb["Terms"]
    col = {name: i + 1 for i, name in enumerate(head)}
    line = {sheet.cell(row=i, column=1).value: i for i in range(2, sheet.max_row + 1)}
    sheet.cell(row=line["Branch"], column=col["Definition"]).value = "A place where items are lent."
    sheet.cell(row=line["Branch"], column=col["Status"]).value = "reviewed"
    sheet.cell(row=line["Overdue fee"], column=col["Name"]).value = "Overdue charge"
    sheet.cell(row=line["Loan"], column=col["Status"]).value = "sorted"                      # not a status
    sheet.append(["Hold request", "A request to reserve an item.", "", "Lending policy", "approved"])
    sheet.append(["Courier run", "", "", "", "reviewed"])                                     # reviewed needs a definition
    out = io.BytesIO()
    wb.save(out)
    got = client.post("/api/vocab/import/read", files={"file": ("vocabulary.xlsx", out.getvalue(), "application/octet-stream")}, headers=H).json()
    assert got["kind"] == "reimport" and got["same"] == 0 and [n["label"] for n in got["new"]] == ["Hold request", "Courier run"]
    changed = {c["name"]: c["fields"] for c in got["changed"]}
    assert changed == {"Branch": {"definition": ["", "A place where items are lent."], "status": ["draft", "reviewed"]}, "Overdue fee": {"label": ["Overdue fee", "Overdue charge"]}}
    assert len(got["problems"]) == 1 and "Loan" in got["problems"][0] and "sorted" in got["problems"][0]
    done = post(client, "/api/vocab/reimport", {"new": got["new"], "changed": got["changed"]}, 201)
    assert done["added"] == 2 and done["updated"] == 2 and [x["name"] for x in done["refused"]] == ["Courier run"] and "Added as a draft" in done["refused"][0]["why"]
    after = {t["label"]: t for t in client.get("/api/vocab").json()["terms"]}
    assert after["Branch"]["status"] == "reviewed" and after["Overdue charge"]["iri"] == terms["Overdue fee"]["iri"]                 # another name, the same term
    assert after["Hold request"]["status"] == "approved" and after["Hold request"]["source"] == "Lending policy" and after["Courier run"]["status"] == "draft" and after["Loan"]["status"] == "approved"
    # an ordinary sheet is still read as a sheet
    assert client.post("/api/vocab/import/read", files={"file": ("terms.csv", b"term;definition\nShelf;A board for books.", "text/csv")}, headers=H).json()["kind"] == "table"


def test_a_workspace_holds_several_vocabulary_files_named_by_the_person(ws, client):
    got = client.get("/api/vocab").json()
    assert got["file"] == "vocabulary.ttl" and got["files"] == ["vocabulary.ttl"]         # the first one, before it exists
    spine = post(client, "/api/vocab/terms", {"label": "Spine", "definition": "The back of a volume."}, 201)
    assert spine["iri"].startswith("https://example.org/vocabulary/")
    made = post(client, "/api/vocab/files", {"name": "paper terms"}, 201)
    assert made["file"] == "paper terms.ttl" and made["files"] == ["paper terms.ttl", "vocabulary.ttl"] and made["terms"] == []
    assert (ws / "paper terms.ttl").is_file()                                             # an ordinary file of the workspace, at once
    grain = post(client, "/api/vocab/terms", {"label": "Grain direction", "definition": "The way the fibres run."}, 201)
    assert grain["iri"].startswith("https://example.org/paper-terms/")                    # each file has its own address for terms
    assert "Grain direction" in (ws / "paper terms.ttl").read_text() and "Grain direction" not in (ws / "vocabulary.ttl").read_text()
    # the one being worked on is remembered, and changed by name
    assert [t["label"] for t in client.get("/api/vocab").json()["terms"]] == ["Grain direction"]
    assert [t["label"] for t in post(client, "/api/vocab/file", {"name": "vocabulary.ttl"})["terms"]] == ["Spine"]
    assert client.get("/api/vocab").json()["file"] == "vocabulary.ttl"
    # the taxonomy and the export follow the same file
    post(client, "/api/vocab/file", {"name": "paper terms.ttl"})
    assert client.get("/api/taxonomy").json()["total"] == 1
    out = client.post("/api/vocab/export", json={"kind": "ttl"}, headers=H)
    assert out.status_code == 200 and "paper terms.ttl" in out.headers["content-disposition"]
    # names: plain, and not taken; a file that is no vocabulary cannot be worked on as one
    post(client, "/api/vocab/files", {"name": "paper terms"}, 409)
    post(client, "/api/vocab/files", {"name": "../outside"}, 422)
    (ws / "ontology.ttl").write_text("@prefix owl: <http://www.w3.org/2002/07/owl#> .\n<http://ex.org/A> a owl:Class .\n")
    store.WORKSPACE.invalidate()
    post(client, "/api/vocab/file", {"name": "ontology.ttl"}, 404)
    # a vocabulary file is no ontology, whatever its name: not offered for competency questions
    assert client.get("/api/questions").json()["available"] == ["ontology.ttl"]
    # a vocabulary file that came another way (from a colleague, by Git) is found by what it holds
    (ws / "from-git.ttl").write_text((ws / "paper terms.ttl").read_text())
    store.WORKSPACE.invalidate()
    assert client.get("/api/vocab").json()["files"] == ["from-git.ttl", "paper terms.ttl", "vocabulary.ttl"]
    # the file being worked on was removed: the first one is worked on again
    (ws / "paper terms.ttl").unlink()
    store.WORKSPACE.invalidate()
    assert client.get("/api/vocab").json()["file"] == "vocabulary.ttl"


def test_a_draft_or_an_import_names_the_vocabulary_file_its_terms_go_to(ws, client):
    post(client, "/api/vocab/terms", {"label": "Spine", "definition": "The back of a volume."}, 201)
    assert vocab.choose("") == "vocabulary.ttl" and vocab.choose(None) == "vocabulary.ttl"     # nothing named: the one being worked on
    assert vocab.choose("glue faults") == "glue faults.ttl" and vocab.current() == "glue faults.ttl"      # a new name makes the file
    assert vocab.choose("vocabulary.ttl") == "vocabulary.ttl" and vocab.current() == "vocabulary.ttl"     # a file that is there is taken
    assert sorted(vocab.files()) == ["glue faults.ttl", "vocabulary.ttl"]


def test_a_vocabulary_file_is_renamed_and_removed_and_stays_out_of_the_ontology_files(ws, client):
    post(client, "/api/vocab/terms", {"label": "Spine", "definition": "The back of a volume."}, 201)
    post(client, "/api/vocab/files", {"name": "paper-terms"}, 201)
    post(client, "/api/vocab/terms", {"label": "Grain direction", "definition": "The way the fibres run."}, 201)
    flags = {f["name"]: f["vocabulary"] for f in client.get("/api/files").json()["files"]}
    assert flags == {"paper-terms.ttl": True, "vocabulary.ttl": True}                       # marked, so the Files panel leaves them to their page
    got = client.put("/api/vocab/file", json={"name": "paper stock"}, headers=H)
    assert got.status_code == 200 and got.json()["file"] == "paper stock.ttl" and got.json()["files"] == ["paper stock.ttl", "vocabulary.ttl"]
    assert (ws / "paper stock.ttl").is_file() and not (ws / "paper-terms.ttl").exists() and [t["label"] for t in got.json()["terms"]] == ["Grain direction"]
    assert client.put("/api/vocab/file", json={"name": "vocabulary"}, headers=H).status_code == 409      # a name that is taken
    assert client.put("/api/vocab/file", json={"name": "a/b"}, headers=H).status_code == 422
    gone = client.delete("/api/vocab/file", headers=H).json()
    assert gone["removed"] == "paper stock.ttl" and gone["file"] == "vocabulary.ttl" and gone["files"] == ["vocabulary.ttl"] and [t["label"] for t in gone["terms"]] == ["Spine"]
    assert not (ws / "paper stock.ttl").exists() and "Grain direction" in (ws / gone["kept"]).read_text()      # in the trash, not erased
    # the last one can go too: the first name is worked on again, empty
    last = client.delete("/api/vocab/file", headers=H).json()
    assert last["file"] == "vocabulary.ttl" and last["terms"] == [] and not (ws / "vocabulary.ttl").exists()
