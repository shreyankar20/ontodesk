"""The assistant: off by default, its settings, and reading a file for terms (with a stand-in for the model)."""
import pytest
from fastapi.testclient import TestClient

from ontodesk.core import assist_terms, assistant, store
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


def test_the_assistant_is_off_until_switched_on_and_never_shows_its_key(ws, client):
    st = client.get("/api/assistant").json()
    assert st["settings"]["mode"] == "off" and st["models"] == [] and st["reachable"] is None and st["computer"]["tier"] in ("small", "medium", "large", None)
    r = client.post("/api/assistant/terms/text", json={"text": "Loan: borrowing"}, headers=H)
    assert r.status_code == 409 and r.json()["code"] == "llm_off"                                    # nothing is read while it is off
    assert client.put("/api/assistant", json={"mode": "other", "url": "ftp://x", "model": "m"}, headers=H).status_code == 422
    st = client.put("/api/assistant", json={"mode": "other", "url": "http://127.0.0.1:9/v1", "model": "m", "key": "s3cret"}, headers=H).json()
    assert st["settings"] == {"mode": "other", "url": "http://127.0.0.1:9/v1", "model": "m", "hasKey": True} and "s3cret" not in client.get("/api/assistant").text
    assert st["reachable"] is False and "127.0.0.1:9" in st["error"]                                  # said plainly, not a crash
    assert client.put("/api/assistant", json={"mode": "other"}, headers=H).json()["settings"]["hasKey"] is True      # the key stays when it is not sent again
    assert client.put("/api/assistant/context", json={"text": " ARE means a legal entity. "}, headers=H).json()["context"] == "ARE means a legal entity."
    assert assistant.parse_json('Here you go:\n```json\n{"terms": []}\n```') == {"terms": []}


def test_a_sheet_is_read_for_terms_and_each_is_compared_with_the_vocabulary(ws, client, monkeypatch):
    for label, definition, alt in (("Member", "A person allowed to borrow items.", []), ("Overdue fee", "A charge for returning an item late.", ["Late fee"]), ("Branch", "A machine in a factory.", [])):
        client.post("/api/vocab/terms", json={"label": label, "definition": definition, "alt": alt}, headers=H)
    asked = []

    def fake(system, user, max_tokens=1200):
        asked.append(user)
        if "NEW:" in user:                           # the comparing step
            return {"same": [{"n": 1, "existing": "Member"}]}
        return {"terms": [
            {"name": "Borrower", "definition": "A person who is allowed to borrow items from the library.", "also": ["brw_no"], "from": "brw_no"},
            {"name": "Loan", "definition": "The lending of one item for a period.", "also": [], "from": "loan_id"},
            {"name": "Late fee", "definition": "Money charged when an item comes back late.", "from": "fee"},
            {"name": "Branch", "definition": "A place where a library lends its items.", "from": "brn_cd"},
            {"name": "ZQX", "definition": "", "from": "zqx"},
            {"name": "x"}, "junk"]}
    monkeypatch.setattr(assistant, "chat", fake)
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "local", "url": "", "model": "stand-in", "key": ""})
    sheet = "loan_id;brw_no;fee;brn_cd;zqx\n" + "\n".join(f"L{i:03d};B{i % 7};{i % 3}.50;{'NSW'[i % 3]};q" for i in range(40))
    r = client.post("/api/assistant/terms/read", files={"file": ("loans.csv", sheet.encode(), "text/csv")}, headers=H)
    assert r.status_code == 202 and r.json()["about"] == "5 columns, 40 rows"
    assist_terms.wait()
    got = client.get("/api/assistant/terms").json()
    assert got["status"] == "done" and got["error"] is None
    # the model saw the column names and a few values of each, not the forty rows
    assert "brw_no: B0, B1, B2" in asked[0] and "L039" not in asked[0] and asked[0].count("L0") <= 5
    kinds = {t["name"]: t["match"]["kind"] for t in got["terms"]}
    assert kinds == {"Borrower": "same", "Loan": "new", "Late fee": "same", "Branch": "clash", "ZQX": "new"}
    by = {t["name"]: t for t in got["terms"]}
    assert by["Borrower"]["match"]["term"] == "Member" and by["Late fee"]["match"]["term"] == "Overdue fee" and by["ZQX"]["unsure"] is True and by["Borrower"]["also"] == ["brw_no"]

    done = client.post("/api/assistant/terms/apply", json={"source": "loans.csv", "items": [
        {"action": "add", "name": "Loan", "definition": "The lending of one item for a period.", "also": []},
        {"action": "alt", "iri": by["Borrower"]["match"]["iri"], "name": "Borrower", "also": ["brw_no"]}]}, headers=H)
    assert done.status_code == 201 and done.json() == {"added": 1, "skipped": 0, "named": 1}
    terms = {t["label"]: t for t in client.get("/api/vocab").json()["terms"]}
    assert terms["Loan"]["status"] == "draft" and terms["Loan"]["suggested"] is True and terms["Loan"]["source"] == "loans.csv"
    assert terms["Member"]["alt"] == ["Borrower", "brw_no"] and terms["Member"]["suggested"] is False
    assert "Suggested by the assistant" in (ws / "vocabulary.ttl").read_text()
    # reviewing a suggested term takes the mark off
    client.post("/api/vocab/status", json={"iris": [terms["Loan"]["iri"]], "status": "reviewed"}, headers=H)
    assert client.get("/api/vocab").json()["terms"][1]["label"] == "Loan" and not next(t for t in client.get("/api/vocab").json()["terms"] if t["label"] == "Loan")["suggested"]


def _docx(paragraphs):
    import io
    import zipfile
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


POLICY = ["Lending Policy", "A Standard Operating Procedure (SOP) describes how a task is done. Each SOP names a Process Owner.",
          "The Process Owner approves the procedure. An overdue fee is charged when an item comes back late. The overdue fee is set per day.",
          "Members pay the overdue fee at any Branch Office. The Branch Office reports to the Head Librarian. ILL (Interlibrary Loan) requests go to the Head Librarian.",
          "Reservation: asking for an item that is out on loan."]


def test_a_document_gives_candidate_terms_by_rules_alone(ws, client):
    """Without the assistant: glossary lines come with their definition, phrases that look like terms without one."""
    r = client.post("/api/vocab/import/read", files={"file": ("policy.docx", _docx(POLICY), "application/octet-stream")}, headers=H)
    assert r.status_code == 200, r.text
    terms = {t["label"]: t for t in r.json()["terms"]}
    assert terms["Reservation"]["definition"].startswith("asking for an item")
    assert terms["Standard Operating Procedure"]["alt"] == ["SOP"] and terms["Interlibrary Loan"]["alt"] == ["ILL"] and terms["Standard Operating Procedure"]["definition"] == ""
    assert {"Process Owner", "Branch Office", "Head Librarian", "Overdue fee"} <= set(terms)
    assert client.post("/api/vocab/import/read", files={"file": ("broken.docx", b"not a zip", "application/octet-stream")}, headers=H).status_code == 422


def test_a_document_is_read_through_its_candidates_and_a_failing_model_leaves_what_was_found(ws, client, monkeypatch):
    calls = []

    def fake(system, user, max_tokens=1200):
        calls.append(user)
        if len(calls) == 2:
            raise store.ApiError(502, "llm", "The model service answered with an error: out of memory")
        return {"terms": [{"name": "Standard Operating Procedure", "definition": "A description of how a task is done.", "from": "1"},
                          {"name": "Process Owner", "definition": "The person who approves a procedure.", "from": "Process Owner"}]}
    monkeypatch.setattr(assistant, "chat", fake)
    monkeypatch.setattr(assistant, "embed", lambda texts: None)
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "local", "url": "", "model": "stand-in", "key": ""})
    monkeypatch.setattr(assist_terms, "PER_ASK", 3)
    r = client.post("/api/assistant/terms/read", files={"file": ("policy.docx", _docx(POLICY), "application/octet-stream")}, headers=H)
    assert r.status_code == 202 and r.json()["kind"] == "text"
    assist_terms.wait()
    got = client.get("/api/assistant/terms").json()
    assert got["status"] == "failed" and "out of memory" in got["error"] and len(calls) == 2
    by = {t["name"]: t for t in got["terms"]}
    assert set(by) == {"Reservation", "Standard Operating Procedure", "Process Owner"}                  # the glossary line needed no model
    assert by["Standard Operating Procedure"]["also"] == ["SOP"] and "describes how a task is done" in by["Standard Operating Procedure"]["from"]
    # the model was shown phrases with a sentence each, not the whole document
    assert "seen in:" in calls[0] and calls[0].count("\n") < 30
