"""Reading several files in the background: the queue, the pooled list, the model asked once per term, and what is kept."""
import pytest
from fastapi.testclient import TestClient

from ontodesk.core import assistant, readings, store
from ontodesk.main import app

from . import corpus

H = {"X-OntoDesk": "1"}
NOTES = [("h1", "Notes for the branch desk"),
         ("p", "A hold request is kept for seven days. Each hold request names the member and the item."),
         ("p", "The overdue fee is settled at the branch desk. A fee waiver needs the branch manager."),
         ("p", "A pickup notice means a message that tells a member an item is ready to be collected."),
         ("p", "The courier run brings items between branches twice a week. The courier run leaves in the morning.")]


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(root), [], str(tmp_path / "state"))
    yield root
    readings.discard()
    store.configure(None, [], str(tmp_path / "state"))


@pytest.fixture
def client():
    return TestClient(app)


def send(client, files, plain=True):
    return client.post(f"/api/readings?plain={'true' if plain else 'false'}", files=[("files", (n, d, "application/octet-stream")) for n, d in files], headers=H)


def test_several_files_are_read_in_the_background_into_one_list(ws, client):
    assert client.get("/api/readings").json()["status"] == "none"
    policy = corpus.docx(corpus.EN)                  # the same bytes each time: a file is known by its content
    r = send(client, [("policy.docx", policy), ("notes.docx", corpus.docx(NOTES)), ("broken.docx", b"not a zip"), ("policy-copy.docx", policy)])
    assert r.status_code == 202 and [f["name"] for f in r.json()["files"]] == ["policy.docx", "notes.docx", "broken.docx"]      # the same file twice is taken once
    readings.wait()
    st = client.get("/api/readings").json()
    by = {f["name"]: f for f in st["files"]}
    assert st["status"] == "done" and st["percent"] == 100 and by["policy.docx"]["state"] == "read" and by["broken.docx"]["state"] == "failed" and "could not be read" in by["broken.docx"]["error"]
    got = client.get("/api/readings/result").json()
    terms = {t["name"]: t for t in got["terms"]}
    assert st["toReview"] == len(got["terms"]) > 20 and got["files"] == ["policy.docx", "notes.docx"]
    hold = terms["Hold request"]                     # in both files: one row, with sentences from each, the files named
    assert hold["files"] == ["policy.docx", "notes.docx"] and {e["file"] for e in hold["evidence"]} == {"policy.docx", "notes.docx"} and "in 2 files" in hold["why"]
    assert hold["definition"].startswith("A request by a member") and hold["origin"] == "document" and hold["match"]["kind"] == "new"
    # the two files define "pickup notice" differently, or only one does: the definition is there, and nothing is lost
    assert terms["Pickup notice"]["definition"].startswith("A message that tells a member") and terms["Courier run"]["files"] == ["notes.docx"]
    assert send(client, [("terms.ttl", b"@prefix : <urn:x:> .")]).status_code == 415

    # accepted rows go into the vocabulary and leave the list; the rest wait
    done = client.post("/api/readings/apply", json={"items": [{"id": hold["id"], "action": "add", "name": hold["name"], "definition": hold["definition"], "also": [], "origin": "document", "files": hold["files"]},
                                                              {"id": terms["Courier run"]["id"], "action": "add", "name": "Courier run", "definition": "", "also": [], "origin": "", "files": ["notes.docx"], "page": None}]}, headers=H).json()
    assert done["added"] == 2 and done["left"] == len(got["terms"]) - 2
    vocab = {t["label"]: t for t in client.get("/api/vocab").json()["terms"]}
    assert vocab["Hold request"]["source"] == "policy, notes" and vocab["Hold request"]["suggested"] is False and vocab["Courier run"]["suggested"] is True
    again = {t["name"]: t for t in client.get("/api/readings/result").json()["terms"]}
    assert "Hold request" not in again and "Overdue fee" in again
    assert client.post("/api/readings/drop", json={"ids": [again["Overdue fee"]["id"]]}, headers=H).json()["left"] == len(again) - 1
    # a file read before is not read again: what it gave is kept by its content
    kept = sorted(p.name for p in (ws / ".ontodesk" / "readings" / "cache").iterdir())
    assert len(kept) == 2
    send(client, [("policy-again.docx", policy)])
    readings.wait()
    assert sorted(p.name for p in (ws / ".ontodesk" / "readings" / "cache").iterdir()) == kept and client.get("/api/readings").json()["status"] == "done"
    assert client.delete("/api/readings", headers=H).json()["status"] == "none" and client.get("/api/readings/result").json()["terms"] == []


def test_the_model_is_asked_once_per_term_for_the_whole_batch_several_questions_together(ws, client, monkeypatch):
    import threading
    import time
    asked, together, peak = [], [0], [0]
    lock = threading.Lock()

    def fake(system, user, max_tokens=1200):
        with lock:
            together[0] += 1
            peak[0] = max(peak[0], together[0])
            asked.append(user)
        time.sleep(0.15)
        lines = [ln for ln in user.split("Phrases found")[-1].splitlines() if ln[:1].isdigit() and ". " in ln[:5]]      # the numbered list, not the text before it
        with lock:
            together[0] -= 1
        if "Courier run" in user and sum("Courier run" in a for a in asked) == 1:
            raise store.ApiError(502, "llm_answer", "The model did not answer in the form the app asked for.")      # the first time; asked again, it answers
        return {"terms": [{"n": n + 1, "keep": "Branch desk" not in ln.split("::")[0], "definition": "Defined by the stand-in." if "Courier run" in ln.split("::")[0] else ""} for n, ln in enumerate(lines)]}
    monkeypatch.setattr(assistant, "chat", fake)
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "gateway", "url": "http://x", "model": "stand-in", "key": "", "auth": "bearer", "keyFrom": None})
    monkeypatch.setattr(readings.assist_terms, "PER_ASK_LARGE", 6)
    r = send(client, [("policy.docx", corpus.docx(corpus.EN)), ("notes.docx", corpus.docx(NOTES))], plain=False)
    assert r.status_code == 202 and r.json()["model"] == "stand-in" and r.json()["outside"] is True
    readings.wait()
    st = client.get("/api/readings").json()
    assert st["status"] == "done" and st["asked"] == st["answered"] > 12 and st["error"] is None and st["skipped"] == 0
    assert 1 < peak[0] <= readings.ASK_AT_ONCE                                                      # several questions were under way together, never more than the limit
    listed = [ln.split(". ", 1)[1].split(" (")[0].split(" ::")[0].strip() for a in asked for ln in a.split("Phrases found")[-1].splitlines() if ln[:1].isdigit() and ". " in ln[:5]]
    assert "Hold request" not in listed and "Loan period" not in listed                               # what a document defines is never put to the model
    assert listed.count("Branch manager") == 1 or len(asked) > len({a.split("Phrases found")[-1] for a in asked})      # in both files, asked once (a question sent again after a bad answer aside)
    assert all(a.startswith("A document:") for a in asked) and any("missing" in a for a in asked)   # an outside model gets each file's text once, and is asked what the list lacks
    terms = {t["name"]: t for t in client.get("/api/readings/result").json()["terms"]}
    assert terms["Courier run"]["definition"] == "Defined by the stand-in." and terms["Courier run"]["origin"] == "assistant"
    assert terms["Branch desk"]["dropped"] is True and st["leftOut"] >= 1 and terms["Hold request"]["origin"] == "document"      # left out, and kept apart in the list


def test_what_is_faint_in_each_file_can_be_clear_across_them():
    from ontodesk.core import readings as rd, termscan

    def faint(name, score):
        return {"key": name.lower(), "lang": "en", "name": name, "count": 1, "score": score, "text": f"The {name.lower()} is checked each week.", "page": None}

    def listed(name, score, weak):
        return {"key": name.lower(), "lang": "en", "name": name, "also": [], "count": 2, "sections": 1, "score": score, "weak": weak, "sure": False, "definition": "",
                "evidence": [{"text": f"A {name.lower()} is kept.", "page": None, "section": ""}], "why": [], "broader": None}
    files = [("stacks.pdf", {"terms": [listed("Hold shelf", 2.0, False), listed("Day locker", 0.7, True)], "faint": [faint("Courier run", 0.5), faint("Reading slip", 0.3), faint("Night box", 0.45)]}),
             ("desk.pdf", {"terms": [listed("Day locker", 0.6, True)], "faint": [faint("Courier run", 0.4), faint("Night box", 0.4)]}),
             ("branch.pdf", {"terms": [], "faint": [faint("Courier run", 0.4), faint("Reading slip", 0.3)]})]
    got = {t["name"]: t for t in rd.pool(files)}
    assert 0.5 + 0.4 + 0.4 >= termscan.KEEP > 0.45 + 0.4
    assert not got["Hold shelf"]["weak"]                                    # one file offers it
    assert not got["Day locker"]["weak"]                                    # two files list it, each only weakly
    assert not got["Courier run"]["weak"] and not got["Courier run"]["sure"] and got["Courier run"]["files"] == ["stacks.pdf", "desk.pdf", "branch.pdf"]      # faint in three files, together over the bar: offered, not ticked
    assert got["Courier run"]["evidence"] and "in 3 files" in got["Courier run"]["why"]
    assert "Night box" not in got and "Reading slip" not in got            # faint, and the files together do not carry it
    # one file alone: nothing changes
    alone = {t["name"]: t for t in rd.pool(files[:1])}
    assert set(alone) == {"Hold shelf", "Day locker"} and alone["Day locker"]["weak"]


def test_while_the_model_is_asked_the_page_knows_how_far_it_is_and_what_is_answered_can_be_reviewed(ws, client, monkeypatch):
    import threading
    import time
    hold = threading.Event()                 # the second question stays out until the test lets it go
    calls, lock = [0], threading.Lock()

    def fake(system, user, max_tokens=1200):
        with lock:
            calls[0] += 1
            mine = calls[0]
        if mine >= 2:
            hold.wait(20)
        lines = [ln for ln in user.split("Phrases found")[-1].splitlines() if ln[:1].isdigit() and ". " in ln[:5]]
        return {"terms": [{"n": n + 1, "keep": True, "definition": "Defined by the stand-in."} for n, ln in enumerate(lines)]}
    monkeypatch.setattr(assistant, "chat", fake)
    monkeypatch.setattr(assistant, "settings", lambda: {"mode": "gateway", "url": "http://x", "model": "stand-in", "key": "", "auth": "bearer", "keyFrom": None})
    monkeypatch.setattr(readings, "ASK_AT_ONCE", 1)
    assert send(client, [("policy.docx", corpus.docx(corpus.EN)), ("notes.docx", corpus.docx(NOTES))], plain=False).status_code == 202
    for _ in range(200):                     # until the first answer is in and the second question is out
        st = client.get("/api/readings").json()
        if st.get("questionsDone") == 1 and st.get("waitingSince") and st.get("partial"):
            break
        time.sleep(0.05)
    try:
        assert st["running"] and st["step"] == "asking" and st["questions"] >= 2 and st["questionsDone"] == 1 and 0 < st["answered"] < st["asked"]
        assert st["waitingSince"] and st["partial"] is True and st["toReview"] > 0          # since when the question still out has been waiting; and a list is there already
        got = client.get("/api/readings/result").json()
        assert got["partial"] is True and all(t["definition"] for t in got["terms"])        # what a document defines and what the model answered; nothing that still waits
        first = next(t for t in got["terms"] if t["origin"] == "assistant")
        done = client.post("/api/readings/apply", json={"items": [{"id": first["id"], "action": "add", "name": first["name"], "definition": first["definition"], "also": [], "origin": "assistant", "files": first["files"]}]}, headers=H)
        assert done.status_code == 201 and done.json()["added"] == 1
    finally:
        hold.set()
    readings.wait()
    st = client.get("/api/readings").json()
    assert st["status"] == "done" and st["partial"] is False and st["waitingSince"] is None and st["questionsDone"] == st["questions"]
    end = client.get("/api/readings/result").json()
    assert end["partial"] is False and first["name"] not in [t["name"] for t in end["terms"]]      # what was accepted in between does not come back at the end
    assert len(end["terms"]) > len(got["terms"]) - 1
