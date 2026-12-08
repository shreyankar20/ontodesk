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
    assert st["settings"] == {"mode": "gateway", "url": "http://127.0.0.1:9/v1", "model": "m", "hasKey": True, "keyFrom": "setting", "auth": "bearer", "external": True}
    assert "s3cret" not in client.get("/api/assistant").text                                          # "other" is the earlier name of the gateway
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


def test_a_document_gives_its_terms_without_the_assistant(ws, client):
    """Without the assistant: what the document defines comes with its definition, phrases that look like terms without one."""
    r = client.post("/api/vocab/import/read", files={"file": ("policy.docx", _docx(POLICY), "application/octet-stream")}, headers=H)
    assert r.status_code == 200, r.text
    terms = {t["label"]: t for t in r.json()["terms"]}
    assert terms["Reservation"]["definition"] == "Asking for an item that is out on loan."
    assert terms["Standard Operating Procedure"]["alt"] == ["SOP"] and terms["Interlibrary Loan"]["alt"] == ["ILL"] and terms["Standard Operating Procedure"]["definition"] == ""
    assert {"Process Owner", "Branch Office", "Head Librarian", "Overdue fee"} <= set(terms) and "SOP" not in terms and "Item" not in terms
    assert client.post("/api/vocab/import/read", files={"file": ("broken.docx", b"not a zip", "application/octet-stream")}, headers=H).status_code == 422
    # the same through the reading job, which also compares with the vocabulary and keeps the evidence
    client.post("/api/vocab/terms", json={"label": "Overdue fee", "definition": "A charge for a late return."}, headers=H)
    r = client.post("/api/assistant/terms/read?plain=true", files={"file": ("policy.docx", _docx(POLICY), "application/octet-stream")}, headers=H)
    assert r.status_code == 202 and r.json()["plain"] is True and r.json()["model"] == ""
    assist_terms.wait()
    got = client.get("/api/assistant/terms").json()
    by = {t["name"]: t for t in got["terms"]}
    assert got["status"] == "done" and got["defined"] == 1 and by["Overdue fee"]["match"]["kind"] == "there" and by["Reservation"]["origin"] == "document"
    assert "overdue fee" in by["Overdue fee"]["evidence"][0]["text"].lower() and by["Reservation"]["sure"] is True and by["Process Owner"]["sure"] is False
    # a sheet is not read this way: its terms need the assistant
    assert client.post("/api/assistant/terms/read?plain=true", files={"file": ("a.csv", b"a;b\n1;2", "text/csv")}, headers=H).json()["code"] == "llm_off"


def test_the_model_is_asked_only_about_what_the_document_does_not_define_and_its_failing_leaves_the_rest(ws, client, monkeypatch):
    calls = []

    def fake(system, user, max_tokens=1200):
        calls.append(user)
        if len(calls) == 2:
            raise store.ApiError(502, "llm", "The model service answered with an error: out of memory")
        lines = [ln for ln in user.splitlines() if ln[:1].isdigit()]
        return {"terms": [{"n": n + 1, "keep": "Head Librarian" not in ln.split("::")[0], "definition": "A description of how a task is done." if "Standard Operating" in ln.split("::")[0] else ""} for n, ln in enumerate(lines)]}
    monkeypatch.setattr(assistant, "chat", fake)
    monkeypatch.setattr(assistant, "embed", lambda texts: None)
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "local", "url": "", "model": "stand-in", "key": ""})
    monkeypatch.setattr(assist_terms, "PER_ASK", 4)
    r = client.post("/api/assistant/terms/read", files={"file": ("policy.docx", _docx(POLICY), "application/octet-stream")}, headers=H)
    assert r.status_code == 202 and r.json()["kind"] == "text"
    assist_terms.wait()
    got = client.get("/api/assistant/terms").json()
    assert got["status"] == "failed" and "out of memory" in got["error"] and len(calls) == 2
    by = {t["name"]: t for t in got["terms"]}
    # Reservation is defined by the document: the model never saw it. What the model dropped is kept apart; what it was not reached for stays.
    assert "Reservation" not in calls[0] and by["Reservation"]["origin"] == "document" and got["defined"] == 1
    assert by["Head Librarian"]["dropped"] is True and by["Head Librarian"]["sure"] is False and got["left_out"] == 1      # left out, and shown apart so it can be brought back
    sop = by["Standard Operating Procedure"]
    assert sop["definition"] == "A description of how a task is done." and sop["origin"] == "assistant" and sop["also"] == ["SOP"]
    assert "describes how a task is done" in sop["from"] and {"Process Owner", "Branch Office"} <= set(by)
    # the model was shown each phrase with a sentence or two, by number, not the whole document
    assert calls[0].count("\n") < 12 and "1. Interlibrary Loan (ILL) ::" in calls[0] and "Reservation: asking" not in calls[0]


def test_outside_services_are_asked_each_in_its_own_form_with_its_own_key(ws, client, monkeypatch):
    """Anthropic, OpenAI, Google and a gateway, each played by a stand-in that checks the key and the form of the question."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    seen = []

    class Stand(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code, obj):
            raw = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def handle_any(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            path, hd = self.path, self.headers
            seen.append((path, body))
            answer = '{"ok": true}'
            if path.startswith("/anthropic"):
                if hd.get("x-api-key") != "key-a" or hd.get("anthropic-version") != "2023-06-01":
                    return self.reply(401, {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}})
                if path.startswith("/anthropic/models"):
                    return self.reply(200, {"data": [{"id": "claude-stand-in", "display_name": "Stand-in"}]})
                assert path == "/anthropic/messages" and body["system"] and body["messages"][0]["role"] == "user" and "temperature" not in body
                return self.reply(200, {"content": [{"type": "text", "text": answer}], "stop_reason": "end_turn"})
            if path.startswith("/gemini"):
                if hd.get("x-goog-api-key") != "key-g":
                    return self.reply(403, {"error": {"message": "API key not valid"}})
                if path.startswith("/gemini/models?"):
                    return self.reply(200, {"models": [{"name": "models/gem-stand-in", "supportedGenerationMethods": ["generateContent"]},
                                                       {"name": "models/gem-embedding", "supportedGenerationMethods": ["embedContent"]}]})
                if path == "/gemini/models/gem-embedding:batchEmbedContents":
                    return self.reply(200, {"embeddings": [{"values": [1.0, float(i)]} for i, _ in enumerate(body["requests"])]})
                assert path == "/gemini/models/gem-stand-in:generateContent" and body["systemInstruction"]["parts"][0]["text"]
                return self.reply(200, {"candidates": [{"content": {"parts": [{"text": answer}]}}]})
            want = "api-key" if path.startswith("/azure") else "Authorization"
            if hd.get(want) != ("key-z" if want == "api-key" else "Bearer key-o"):
                return self.reply(401, {"error": {"message": "Incorrect API key provided"}})
            if path.endswith("/models"):
                return self.reply(200, {"data": [{"id": "gpt-stand-in"}, {"id": "text-embedding-3-small"}, {"id": "whisper-1"}]})
            if path.endswith("/embeddings"):
                return self.reply(200, {"data": [{"index": i, "embedding": [0.5, float(i)]} for i, _ in enumerate(body["input"])]})
            if "temperature" in body:                 # a model that takes no temperature: the app asks again without it
                return self.reply(400, {"error": {"message": "Unsupported parameter: temperature"}})
            return self.reply(200, {"choices": [{"message": {"content": answer}}]})

        do_GET = do_POST = handle_any

    server = ThreadingHTTPServer(("127.0.0.1", 0), Stand)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(assistant, "BASE", {"anthropic": base + "/anthropic", "openai": base + "/openai", "gemini": base + "/gemini"})
    monkeypatch.delenv(assistant.ENV_KEY, raising=False)
    put = lambda body: client.put("/api/assistant", json=body, headers=H).json()                      # noqa: E731
    try:
        st = put({"mode": "anthropic"})
        assert st["reachable"] is False and "Enter your key for Anthropic" in st["error"] and st["settings"]["external"] is True
        st = put({"mode": "anthropic", "key": "wrong", "model": "claude-stand-in"})
        assert st["reachable"] is False and st["error"] == "Anthropic refused the key."
        st = put({"mode": "anthropic", "key": "key-a"})
        assert st["reachable"] is True and st["models"][0]["name"] == "claude-stand-in" and st["models"][0]["title"] == "Stand-in"
        assert client.post("/api/assistant/test", headers=H).json() == {"ok": True, "model": "claude-stand-in"}
        assert assistant.embed(["a"]) is None                                                         # no embeddings there: words are compared instead

        st = put({"mode": "gemini", "key": "key-g", "model": "gem-stand-in"})
        assert [m["name"] for m in st["models"]] == ["gem-stand-in"] and st["settings"]["url"] == ""
        assert client.post("/api/assistant/test", headers=H).json()["ok"] is True
        assert assistant.embed(["a", "b"]) == [[1.0, 0.0], [1.0, 1.0]]

        st = put({"mode": "openai", "key": "key-o", "model": "gpt-stand-in"})
        assert [m["name"] for m in st["models"]] == ["gpt-stand-in"]                                  # only models that answer questions are listed
        assert client.post("/api/assistant/test", headers=H).json()["ok"] is True                     # asked a second time, without the temperature
        assert assistant.embed(["a", "b"]) == [[0.5, 0.0], [0.5, 1.0]]

        st = put({"mode": "gateway", "url": base + "/azure/v1", "key": "key-z", "auth": "api-key", "model": "gpt-stand-in"})
        assert st["reachable"] is True and st["settings"]["auth"] == "api-key"
        assert client.post("/api/assistant/test", headers=H).json()["ok"] is True

        # each service keeps what was entered for it: going back needs no key again, and no key travels to another service
        st = put({"mode": "anthropic"})
        assert st["reachable"] is True and st["settings"]["model"] == "claude-stand-in"
        assert put({"mode": "anthropic", "forgetKey": True})["settings"]["hasKey"] is False
        monkeypatch.setenv(assistant.ENV_KEY, "key-a")                                                # a key given from outside the app is used when none is saved
        st = put({"mode": "anthropic"})
        assert st["reachable"] is True and st["settings"]["keyFrom"] == "environment"
        assert all(k not in client.get("/api/assistant").text for k in ("key-a", "key-g", "key-o", "key-z"))
    finally:
        server.shutdown()


def test_a_gateway_with_a_catalogue_of_its_own_still_gives_its_chat_models():
    got = {"service": "A gateway", "catalog": [
        {"tool": "Chat", "base_path": "/v1/chat/completions", "models": ["alpha-1", "alpha-2"]},
        {"tool": "Other form", "base_path": "/v1/messages", "models": ["beta-1"]},
        {"tool": "Embeddings", "base_path": "/v1/embeddings", "models": []}]}
    assert assistant._names_anywhere(got) == ["alpha-1", "alpha-2"]                     # only what is served in the chat format
    assert assistant._names_anywhere({"models": [{"name": "m1"}, {"id": "m2"}, 7]}) == ["m1", "m2"]
    assert assistant._names_anywhere({"hello": "world"}) == []


def test_the_model_names_what_the_list_lacks_and_a_definition_counts_as_the_documents_only_when_it_stands_there(monkeypatch):
    text = ("The reading room is open to holders of a day pass. A day pass is sold at the return desk. Volumes from the closed stacks are fetched by staff. "
            "The closed stacks hold the older volumes. A carrel of quiet is a desk with side walls where no talking is allowed. "
            "Readers hand volumes back at the return desk before the reading room closes.")
    blocks = [{"kind": "text", "text": text, "level": None, "page": 1, "section": "", "strong": []}]
    asked, picked = [], {}

    def fake(system, user, max_tokens=0):
        asked.append(user)
        listed = [ln.split(". ", 1)[1] for ln in user.split("Phrases found in it:")[1].splitlines() if ln[:1].isdigit()]
        picked.update(quoted=listed[0], own=listed[1], out=listed[2])      # one gets the document's words, one the model's own, one is left out
        say = {listed[0]: assist_terms.sentence_with(listed[0], text), listed[1]: "A thing invented by the stand-in for this test."}
        return {"terms": [{"n": n + 1, "keep": name != listed[2], "quoted": True, "definition": say.get(name, "")} for n, name in enumerate(listed)],
                "missing": [{"name": "carrel of quiet", "definition": "a desk with side walls where no talking is allowed", "quoted": True},
                            {"name": "night depot", "definition": "A box for returns after closing.", "quoted": False}]}
    monkeypatch.setattr(assistant, "chat", fake)
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "gateway", "url": "http://x", "model": "stand-in", "key": ""})
    state = {}
    got = {t["name"]: t for t in assist_terms._read_document(blocks, state, True)}
    assert len(asked) == 1 and '"missing"' in asked[0] and "When in doubt, keep it" in asked[0] and "copy those words" in asked[0]
    assert got[picked["quoted"]]["origin"] == "document"                          # its words stand in the document
    assert got[picked["own"]]["origin"] == "assistant"                            # the model said "quoted", but the words are its own
    assert got["Carrel of quiet"]["added"] is True and got["Carrel of quiet"]["origin"] == "document" and got["Carrel of quiet"]["sure"] is False
    assert "night depot" not in got                                               # not in the document: not taken
    assert got[picked["out"]]["dropped"] is True and state["left_out"] == 1 and state["added"] == 1


def test_a_long_document_goes_to_the_model_in_parts_each_phrase_with_the_first_part_it_stands_in(monkeypatch):
    block = lambda kind, text: {"kind": kind, "text": text, "level": 1 if kind == "heading" else None, "page": 1, "section": "", "strong": []}      # noqa: E731
    filler = "The desk keeps the usual hours and the usual rules apply to every reader of the branch. " * 150      # about 2,400 words
    blocks = [block("heading", "Loans"), block("text", "A shelf mark tells where a volume stands. " + filler),
              block("heading", "Returns"), block("text", "The night depot takes volumes after closing. " + filler)]
    parts = assist_terms.parts_of(blocks)
    assert len(parts) == 2 and parts[0].startswith("Loans") and parts[1].startswith("Returns")      # cut before a heading, each part within one question's size
    assert all(len(p) <= assist_terms.SHORT_CHARS and len(p.split()) <= assist_terms.SHORT_WORDS + 20 for p in parts)
    phrases = [{"name": "Night depot", "also": []}, {"name": "Shelf mark", "also": []}, {"name": "Reader", "also": []}, {"name": "Courier", "also": []}]
    asks, rest = assist_terms.plan(parts, phrases)
    assert [(i, [c["name"] for c in group]) for i, group in asks] == [(0, ["Shelf mark", "Reader"]), (1, ["Night depot"])]      # "Reader" stands in both: asked with the first
    assert [c["name"] for c in rest] == ["Courier"]                               # in neither part: it goes with its sentences
    assert assist_terms.phrase_limit(2000, True) == 120 and assist_terms.phrase_limit(6000, True) == 240 and assist_terms.phrase_limit(6000, False) == 120
    assert assist_terms.phrase_limit(300, True) == 30
    # the whole run: two parts, two questions with the text, each asked once for what the list lacks
    asked = []

    def fake(system, user, max_tokens=0):
        asked.append(user)
        listed = [ln for ln in user.split("Phrases found")[-1].splitlines() if ln[:1].isdigit()]
        return {"terms": [{"n": n + 1, "keep": True, "definition": ""} for n in range(len(listed))], "missing": []}
    monkeypatch.setattr(assistant, "chat", fake)
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "gateway", "url": "http://x", "model": "stand-in", "key": ""})
    state = {}
    assist_terms._read_document(blocks, state, True)
    assert state["parts"] == 2 and len(asked) == 2 and all(a.startswith("A document:") and '"missing"' in a for a in asked)
    assert "Loans" in asked[0] and "Returns" not in asked[0].split("Phrases found")[0] and "Returns" in asked[1]
    # a sheet's rows are never handed over as text, and neither is anything to a model on this computer
    asked.clear()
    assist_terms._read_document(blocks, {}, True, text_ok=False)
    assert asked and not any(a.startswith("A document:") for a in asked)
