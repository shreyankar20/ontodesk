"""Reading several files for terms, in the background, with one list to go through at the end.

The files wait in a queue and are read one after the other: each into its blocks and its phrases (see `docs`
and `termscan`). What a file gave is kept by the content of the file, so the same file is never read twice.
Then the phrases of all files are pooled: a term found in three documents is one term, with the sentences it
stands in from each of them, and with every definition the documents give it. The model, when one is on, is
asked once per term for the whole batch, several questions at a time.

Everything is kept in the workspace (`.ontodesk/readings`): the files that wait, what each gave, and the list to
review. The reading goes on while the user works elsewhere in the app; what is finished survives closing it."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from ontodesk.core import taxonomy, assist_terms, assistant, docs, nlp, store, termscan, vocab
from ontodesk.core.store import ApiError, now_iso
from ontodesk.versions import workspace as wsmod

VERSION = 10                    # of what a file gives: raised when the reading changes, so kept results are made anew
MAX_FILES = 30
ASK_AT_ONCE = 4                # questions to an outside model that are under way together
KINDS = (".pdf", ".docx", ".pptx", ".html", ".htm", ".txt", ".md", ".csv", ".tsv", ".xlsx", ".xlsm")
_lock = threading.Lock()
_job: dict = {"thread": None, "stop": False, "root": None}


def _dir(root: Path | None = None) -> Path:
    root = root or store.WORKSPACE.root
    if root is None:
        raise ApiError(400, "no_workspace", "Reading files needs a workspace.")
    return Path(root) / wsmod.VERSIONS_DIR / "readings"


def _load(root: Path | None = None) -> dict:
    try:
        data = json.loads((_dir(root) / "batch.json").read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("files"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"files": [], "status": "none"}


def _save(state: dict, root: Path | None = None) -> None:
    d = _dir(root)
    d.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(d / "batch.json", json.dumps(state, ensure_ascii=False).encode("utf-8"))


def _running(root: Path | None = None) -> bool:
    t = _job["thread"]
    return bool(t and t.is_alive() and _job["root"] == str(root or store.WORKSPACE.root))


def state() -> dict:
    """Where the reading stands: each file, how far the whole is, and whether a list waits to be gone through."""
    if store.WORKSPACE.root is None:
        return {"files": [], "status": "none", "percent": 0, "toReview": 0}
    s = _load()
    live = _running()
    if not live and s.get("status") == "running":     # the app was closed while it read: what was under way starts again on Resume
        s["status"] = "interrupted"
        for f in s["files"]:
            if f["state"] == "reading":
                f["state"] = "waiting"
        _save(s)
    files = s["files"]
    done = sum(1 for f in files if f["state"] in ("read", "failed"))
    step = s.get("step") or ""
    part = 0.0
    if files:
        reading = (done + (s.get("pageShare") or 0)) / len(files)
        asked, answered = s.get("asked") or 0, s.get("answered") or 0
        if s.get("plain") or not asked:
            part = reading * (0.95 if step in ("reading", "") else 1) if s.get("status") != "done" else 1.0
        else:
            part = 0.4 * reading + 0.55 * (answered / asked if asked else 0) + (0.05 if step == "done" else 0)
    try:
        waiting = sum(1 for t in json.loads((_dir() / "result.json").read_text(encoding="utf-8")).get("terms") or [] if not t.get("dropped"))      # what the assistant left out waits for no one
    except (OSError, ValueError):
        waiting = 0
    return {**{k: s.get(k) for k in ("status", "step", "plain", "model", "asked", "answered", "leftOut", "skipped", "error", "started", "finished", "doing", "outside",
                                     "questions", "questionsDone", "waitingSince", "busy", "trouble", "partial")},
            "files": [{k: f.get(k) for k in ("id", "name", "state", "error", "words", "pages", "terms", "scanned", "pictures", "kept", "notes")} for f in files],
            "percent": 100 if s.get("status") == "done" else int(100 * min(0.99, part)), "toReview": waiting, "running": live,
            "leftOutFiles": s.get("leftOutFiles") or []}


def add(files: list[tuple], plain: bool, left: list[dict] | None = None) -> dict:
    """Put files in the queue and start reading, or let a reading that is under way take them too. A file is its
    name and its content, or its name and a way to get the content (the files of an archive are fetched one at a
    time). `left` names files that were handed over but are not read, with the reason: they are listed with the batch."""
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "Reading files needs a workspace.")
    s = assistant.settings()
    if not plain and (s["mode"] == "off" or not s["model"]):
        raise ApiError(409, "llm_off", "Switch the assistant on and choose a model first.")
    root = Path(store.WORKSPACE.root)
    with _lock:
        st = _load(root)
        fresh = st.get("status") in ("none", "done", None) and not _running(root)
        if fresh:                                    # a new batch: the files of the last one are gone, its list stays until it is dealt with
            shutil.rmtree(_dir(root) / "in", ignore_errors=True)
            (_dir(root) / "handled.json").unlink(missing_ok=True)      # which rows of the last list were dealt with
            st = {"files": [], "status": "none", "leftOutFiles": []}
        have = {f["sha"] for f in st["files"]}
        bad = [name for name, _ in files if not name.lower().endswith(KINDS)]
        if bad:
            raise ApiError(415, "bad_file", f"{bad[0]} cannot be read this way. Files read in the background are PDF, Word, PowerPoint, Excel, CSV, HTML or text.")
        if len(st["files"]) + len(files) > MAX_FILES:
            raise ApiError(413, "too_many", f"That makes {len(st['files']) + len(files):,} files. At most {MAX_FILES} are read in one go: hand them over in parts.")
        (_dir(root) / "in").mkdir(parents=True, exist_ok=True)
        for name, data in files:
            if callable(data):
                data = data()                        # out of an archive: fetched now, one at a time
            sha = hashlib.sha256(data).hexdigest()
            if sha in have or not data.strip():
                continue                             # the same file twice, or an empty one
            have.add(sha)
            fid = uuid.uuid4().hex[:10]
            (_dir(root) / "in" / fid).write_bytes(data)
            shown = name.replace("\\", "/").strip("/")
            st["files"].append({"id": fid, "name": (shown if len(shown) <= 160 else "…" + shown[-159:]) or "file", "sha": sha, "state": "waiting", "error": None})
        st["leftOutFiles"] = ((st.get("leftOutFiles") or []) + list(left or []))[:400]
        if not st["files"]:
            raise ApiError(422, "empty", "Those files hold nothing to read.")
        st.update({"status": "running", "step": "reading", "plain": plain, "model": "" if plain else s["model"], "outside": (not plain) and s["mode"] in assistant.EXTERNAL,
                   "started": st.get("started") if not fresh else now_iso(), "finished": None, "error": None, "asked": 0, "answered": 0, "leftOut": 0, "skipped": 0, "pageShare": 0})
        st["started"] = st.get("started") or now_iso()
        _save(st, root)
        _start(root)
    return state()


def resume() -> dict:
    root = Path(store.WORKSPACE.root)
    with _lock:
        st = _load(root)
        if not st["files"] or _running(root):
            return state()
        for f in st["files"]:
            if f["state"] in ("reading", "interrupted"):
                f["state"] = "waiting"
        st.update({"status": "running", "step": "reading", "error": None})
        _save(st, root)
        _start(root)
    return state()


def stop() -> dict:
    _job["stop"] = True
    return state()


def remove(fid: str) -> dict:
    """Take a file that still waits out of the queue."""
    root = Path(store.WORKSPACE.root)
    with _lock:
        st = _load(root)
        f = next((x for x in st["files"] if x["id"] == fid), None)
        if f and f["state"] == "waiting":
            st["files"].remove(f)
            (_dir(root) / "in" / fid).unlink(missing_ok=True)
            _save(st, root)
    return state()


def discard() -> dict:
    """Forget the batch and its list. A reading that is under way is stopped first."""
    root = Path(store.WORKSPACE.root)
    _job["stop"] = True
    t = _job["thread"]
    if t and t.is_alive() and _job["root"] == str(root):
        t.join(20)
    with _lock:
        d = _dir(root)
        shutil.rmtree(d / "in", ignore_errors=True)
        (d / "result.json").unlink(missing_ok=True)
        (d / "batch.json").unlink(missing_ok=True)
    return state()


def wait(timeout: float = 300) -> None:
    t = _job["thread"]
    if t:
        t.join(timeout)


# ---------------------------------------------------------------- the reading

def _start(root: Path) -> None:
    if _job["thread"] and _job["thread"].is_alive():
        if _job["root"] == str(root):
            return                                   # the reading under way takes the new files with it
        raise ApiError(409, "running", "Files are still being read in another workspace. Stop that reading first.")
    _job.update({"stop": False, "root": str(root)})
    _job["thread"] = threading.Thread(target=_run, args=(root,), daemon=True, name="ontodesk-readings")
    _job["thread"].start()


def _update(root: Path, **changes) -> dict:
    with _lock:
        st = _load(root)
        st.update(changes)
        _save(st, root)
        return st


def _file_update(root: Path, fid: str, **changes) -> None:
    with _lock:
        st = _load(root)
        for f in st["files"]:
            if f["id"] == fid:
                f.update(changes)
        _save(st, root)


def scan_cached(root: Path, name: str, sha: str, load, pages=None) -> dict:
    """What one file gives: its phrases with their evidence, and some facts about it. Kept by the content of the file,
    so the same file is never read twice, by whatever part of the app. `load()` gives the content when it is needed."""
    cache = _dir(root) / "cache" / f"{sha}-{VERSION}.json"
    try:
        return json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    blocks = docs.blocks_of(name, load(), pages)
    words = sum(len(b["text"].split()) + sum(len(c.split()) for r in b.get("rows") or [] for c in r) for b in blocks)
    if not words:
        raise ApiError(422, "empty", "This file has no text.")
    try:
        scan = termscan.scan(blocks, faint=True)
    except nlp.Missing as err:
        raise ApiError(501, "missing", "Reading documents for terms needs the language parts of the app, which this copy does not have.") from err
    out = {"terms": scan["terms"], "faint": scan.get("faint") or [], "words": scan["words"], "language": scan["language"], "pages": max((b["page"] or 0 for b in blocks), default=0),
           "scanned": len({b["page"] for b in blocks if b.get("scan")}), "pictures": sum(1 for b in blocks if b.get("picture")),
           "notes": [n for b in blocks for n in b.get("notes") or []][:8],
           # the text in parts that each fit one question; a sheet's rows are never handed to a model as text
           "parts": [] if name.lower().endswith((".csv", ".tsv", ".xlsx", ".xlsm")) else assist_terms.parts_of(blocks)[:assist_terms.MAX_PARTS]}
    cache.parent.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(cache, json.dumps(out, ensure_ascii=False).encode("utf-8"))
    return out


def _scan_file(root: Path, f: dict) -> dict:
    def pages(done: int, total: int) -> None:
        _update(root, pageShare=0.9 * done / max(1, total), doing=f"{f['name']}: scanned page {done} of {total}")
    return scan_cached(root, f["name"], f["sha"], lambda: (_dir(root) / "in" / f["id"]).read_bytes(), pages)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", " ", text.lower()).strip()


def pool(per_file: list[tuple[str, dict]]) -> list[dict]:
    """The phrases of all files as one list: the same phrase in several files is one entry, with what each file says."""
    by: dict[tuple, dict] = {}
    for name, got in per_file:
        # what did not make a file's list is taken along in short: faint in each file, a phrase may be clear across them
        rest = [{"key": c["key"], "lang": c.get("lang") or "", "name": c["name"], "also": [], "count": c["count"], "sections": 0, "score": c["score"], "weak": True, "sure": False,
                 "definition": "", "evidence": [{"text": c["text"], "page": c.get("page"), "section": ""}] if c.get("text") else [], "why": [], "broader": None, "faint": True} for c in got.get("faint") or []]
        for c in list(got["terms"]) + rest:
            k = (c.get("lang") or "", c["key"])
            p = by.get(k)
            if p is None:
                p = by[k] = {"key": c["key"], "lang": c.get("lang") or "", "names": Counter(), "also": [], "count": 0, "alone": 0, "score": 0.0, "sum": 0.0, "listed": 0, "files": [], "weak": True, "sure": False,
                             "definitions": [], "evidence": [], "why": [], "broader": None, "sections": 0}
            p["names"][c["name"]] += max(1, c["count"])
            p["also"] += [a for a in c["also"] if a not in p["also"]]
            p["count"] += c["count"]
            p["alone"] += c.get("alone", c["count"])
            p["sections"] += c.get("sections") or 0
            p["score"] = max(p["score"], c["score"])
            p["sum"] += c["score"]
            p["listed"] += not c.get("faint")
            p["files"].append(name)
            p["weak"] = p["weak"] and c["weak"]
            p["sure"] = p["sure"] or c["sure"]
            if c["definition"]:
                p["definitions"].append({"file": name, "text": c["definition"]})
            p["evidence"] += [{**e, "file": name} for e in c["evidence"][:2]]
            p["why"] += [w for w in c["why"] if w not in p["why"] and " times" not in w]
            p["broader"] = p["broader"] or c.get("broader")
    out = []
    for p in by.values():
        n = len(p["files"])
        if not p["listed"] and (n < 2 or p["sum"] < termscan.KEEP):
            continue                                  # faint everywhere, and not enough of it
        kinds = Counter(_norm(d["text"]) for d in p["definitions"])
        first = max(p["definitions"], key=lambda d: kinds[_norm(d["text"])])["text"] if p["definitions"] else ""
        others = [d for d in p["definitions"] if _norm(d["text"]) != _norm(first)]
        # sentences from different files first: how a term is used across the documents says most about it
        seen_files, front, back = set(), [], []
        for e in p["evidence"]:
            (back if e["file"] in seen_files else front).append(e)
            seen_files.add(e["file"])
        why = p["why"] + ([f"in {n} files"] if n > 1 else [])
        out.append({"key": p["key"], "lang": p["lang"], "name": p["names"].most_common(1)[0][0], "also": p["also"][:8], "count": p["count"], "alone": p["alone"], "sections": p["sections"],
                    "score": round(p["score"] + 0.6 * (n - 1), 2),
                    # offered: when one file offers it, when two files list it, or when the files together carry it over the bar
                    "weak": p["weak"] and p["listed"] < 2 and not (n >= 2 and p["sum"] >= termscan.KEEP),
                    "sure": p["sure"] or bool(first) or p["listed"] >= 3, "definition": first,
                    "origin": "document" if first else "", "otherDefinitions": others[:4], "evidence": (front + back)[:6], "why": why, "broader": p["broader"], "files": p["files"]})
    return sorted(out, key=lambda t: (-t["score"], t["name"].lower()))


def _ask_pooled(cands: list[dict]) -> str:
    """As `assist_terms._ask_phrases`, with up to three sentences, taken from different files where there are several."""
    lines = []
    for i, c in enumerate(cands):
        seen = " | ".join(e["text"][:assist_terms.EVIDENCE_CHARS] for e in c["evidence"][:3]) or "(no sentence)"
        lines.append(f"{i + 1}. {c['name']}" + (f" ({', '.join(c['also'][:2])})" if c["also"] else "") + f" :: {seen}")
    return ("Phrases found in a set of documents, each with sentences it stands in:\n" + "\n".join(lines) + "\n\n" + assist_terms._KEEP
            + assist_terms._DEFINE.format(text="sentences say", it="they do") + assist_terms._ANSWER + "}")


PARTS_AT_MOST = 30             # parts of text put to an outside model for one batch (about 90,000 words); beyond that, phrases go with their sentences


def _ask_model(root: Path, terms: list[dict], parts: list[tuple[str, str]], so_far=None) -> tuple[dict, list[dict], int, str | None]:
    """The model's word on each phrase that no document defines: several questions under way together. `parts` are
    (file, text): the documents cut into pieces that each fit one question; a phrase goes with the first piece it
    stands in, and the model is asked once per piece what the list lacks. Phrases that stand in no piece go with
    their sentences. Returns what it said per phrase, the terms it names (each with its file), how many phrases went
    without an answer, and what stopped it, if anything."""
    local = assistant.settings()["mode"] == "local"
    with_text, rest = assist_terms.plan([t for _, t in parts], terms) if parts else ([], terms)
    per = assist_terms.PER_ASK if local else assist_terms.PER_ASK_LARGE
    seen: set[int] = set()
    jobs = []                                         # (file, text, phrases, ask for what the list lacks)
    for at, group in with_text:
        jobs.append((parts[at][0], parts[at][1], group, at not in seen))
        seen.add(at)
    jobs += [("", "", rest[i:i + per], False) for i in range(0, len(rest), per)]
    judged: dict[str, dict] = {}
    added: list[dict] = []
    skipped, error, answered = 0, None, 0
    # what the page shows while it waits: how many questions there are, how many are back, since when the oldest one
    # still out has been waiting, and whether the service said it is busy
    under_way: dict[int, str] = {}
    busy = [0]
    tell = threading.Lock()

    def waiting() -> dict:
        return {"waitingSince": min(under_way.values()) if under_way else None, "busy": busy[0]}
    _update(root, step="asking", asked=len(terms), answered=0, questions=len(jobs), questionsDone=0, waitingSince=None, busy=0, trouble=None, doing=f"Asking the model about {len(terms)} phrases")

    def ask(job):
        _, text, group, more = job
        question = assist_terms._ask_in_text(text, group, missing=more) if text else _ask_pooled(group)
        if _job["stop"]:
            return None
        with tell:
            under_way[id(job)] = now_iso()
            _update(root, **waiting())
        try:
            return send(question, group, more)
        finally:
            with tell:
                under_way.pop(id(job), None)

    def send(question, group, more):
        for attempt in range(5):
            if _job["stop"]:
                return None
            try:
                return assistant.chat(assist_terms._SYSTEM, question, max_tokens=90 * len(group) + 300 + (1500 if more else 0))
            except ApiError as err:
                if err.code == "llm_busy" and attempt < 4:
                    with tell:
                        busy[0] += 1
                        _update(root, busy=busy[0], trouble="The model service says it is busy. The app waits and asks again.")
                    time.sleep(3 * (attempt + 1))    # the service says it has too much to do: wait, then once more
                elif err.code == "llm_answer" and attempt < 1:
                    continue                         # an answer not in the form asked for: once more
                elif err.code == "llm_answer":
                    with tell:
                        _update(root, trouble="Some answers of the model are not in the form the app asks for. Another model may do better: under Assistant, press Find a model that works.")
                    return None
                else:
                    raise
        return None
    done = 0
    with ThreadPoolExecutor(1 if local else ASK_AT_ONCE) as ex:
        sent = {ex.submit(ask, job): job for job in jobs}
        for fut in as_completed(sent):
            file, text, group, _ = sent[fut]
            try:
                got = fut.result()
            except ApiError as err:
                error = error or err.detail
                _job["stop"] = _job["stop"] or err.code in ("llm_down", "llm_off")      # nothing answers: the questions still waiting are not sent
                got = None
            if not isinstance(got, dict) or not isinstance(got.get("terms"), list):
                skipped += len(group)
            else:
                said, new = assist_terms.read_answer(got, group, text, lambda c: c["lang"] + "|" + c["key"], lambda c: " ".join(e["text"] for e in c["evidence"]))
                judged.update(said)
                added += [{**a, "file": file, "seen": assist_terms.sentence_with(a["name"], text), "count": text.lower().count(a["name"].lower())} for a in new]
            answered += len(group)
            done += 1
            with tell:
                _update(root, answered=answered, questionsDone=done, **waiting(), **({"trouble": error} if error else {}))
            if so_far and not _job["stop"]:
                try:
                    so_far(judged, added)             # what is answered can be gone through while the rest is still out
                except Exception:                     # noqa: BLE001  (a list in between that fails must not end the asking)
                    pass
    _update(root, waitingSince=None)
    return judged, added, skipped, error


def _run(root: Path) -> None:
    per_file: list[tuple[str, dict]] = []
    try:
        while True:                                  # files added while it reads are taken too
            if _job["stop"]:
                break
            st = _load(root)
            f = next((x for x in st["files"] if x["state"] == "waiting"), None)
            if f is None:
                break
            _file_update(root, f["id"], state="reading")
            _update(root, step="reading", pageShare=0, doing=f"Reading {f['name']}")
            try:
                got = _scan_file(root, f)
                _file_update(root, f["id"], state="read", words=got["words"], pages=got["pages"], scanned=got["scanned"], pictures=got["pictures"], notes=got.get("notes") or [],
                             terms=sum(1 for c in got["terms"] if not c["weak"]))
            except ApiError as err:
                _file_update(root, f["id"], state="failed", error=err.detail)
            except Exception as err:                 # noqa: BLE001  (one file that cannot be read does not end the others)
                _file_update(root, f["id"], state="failed", error=str(err).splitlines()[0][:240] if str(err) else type(err).__name__)
            _update(root, pageShare=0)
        st = _load(root)
        if _job["stop"]:
            for f in st["files"]:
                if f["state"] == "reading":
                    f["state"] = "waiting"
            st.update({"status": "stopped", "doing": None})
            _save(st, root)
        for f in st["files"]:
            if f["state"] == "read":
                try:
                    per_file.append((f["name"], _scan_file(root, f)))
                except Exception:                    # noqa: BLE001
                    pass
        pooled = pool(per_file)
        found = [t for t in pooled if t["definition"]]
        open_ones = [t for t in pooled if not t["definition"]]
        left_out = skipped = 0
        error = None
        if st.get("plain") or _job["stop"]:
            found += [t for t in open_ones if not t["weak"]]
        else:
            local = assistant.settings()["mode"] == "local"
            words = sum(g["words"] for _, g in per_file)
            strong = [t for t in open_ones if not t["weak"]]
            ask = strong if local else (strong + [t for t in open_ones if t["weak"]][:len(strong)])
            # an outside model gets the text itself, once, in parts that each fit a question; a model on this computer never does
            parts = [] if local else [(n, t) for n, g in per_file for t in g.get("parts") or []][:PARTS_AT_MOST]
            ask = ask[:max(assist_terms.phrase_limit(words, bool(parts)), 25 if parts else min(assist_terms.CANDIDATES * max(1, len(per_file)), words // 10))]
            base = list(found)

            def so_far(judged_now: dict, added_now: list) -> None:
                rows, _ = _judged(pooled, open_ones, base, judged_now, added_now, waiting_too=False)
                with _lock:
                    _write_result(root, rows, st, per_file, partial=True)
                _update(root, partial=True)
            judged, added, skipped, error = _ask_model(root, ask, parts, so_far) if ask or parts else ({}, [], 0, None)
            found, left_out = _judged(pooled, open_ones, base, judged, added, waiting_too=True)
        with _lock:
            _write_result(root, found, st, per_file, partial=False)
            st = _load(root)
            st.update({"status": "stopped" if _job["stop"] and any(f["state"] == "waiting" for f in st["files"]) else "done", "step": "done", "finished": now_iso(), "doing": None,
                       "leftOut": left_out, "skipped": skipped, "error": error, "partial": False, "waitingSince": None})
            _save(st, root)
    except Exception as err:                         # noqa: BLE001  (the job must end with a message, whatever went wrong)
        try:
            _update(root, status="failed", error=str(err).splitlines()[0][:300] if str(err) else type(err).__name__, doing=None, finished=now_iso())
        except Exception:                            # noqa: BLE001
            pass


def _judged(pooled: list[dict], open_ones: list[dict], defined: list[dict], judged: dict, added: list[dict], waiting_too: bool) -> tuple[list[dict], int]:
    """The list from what the documents define and what the model said. `waiting_too`: phrases the model has not been
    asked about, or did not answer, stay when the scan thought well of them (the list at the end); without it they are
    left out for now (a list in between: they follow when their answer is there)."""
    found = list(defined)
    left = []
    for t in open_ones:
        j = judged.get(t["lang"] + "|" + t["key"])
        if j is None:
            if waiting_too and not t["weak"]:
                found.append(t)                        # not judged: it stays when the scan thought well of it
        elif j["keep"]:
            found.append({**t, "definition": j["definition"], "origin": j["origin"], "sure": True})
        elif not t["weak"]:
            left.append({**t, "sure": False, "dropped": True})      # shown apart at the end of the list: a person can bring it back
    # terms the model names that the list lacks: a phrase the scan had but thought little of, or one it never saw
    key = assist_terms._key
    have = {key(t["name"]) for t in found} | {key(a) for t in found for a in t["also"]}
    by_key = {key(t["name"]): t for t in pooled}
    for a in added:
        k = key(a["name"])
        if k in have:
            continue
        have.add(k)
        t = by_key.get(k)
        if t is not None:
            found.append({**t, "definition": a["definition"], "origin": a["origin"], "sure": False, "added": True})
        else:
            found.append({"name": a["name"], "definition": a["definition"], "also": [], "origin": a["origin"],
                          "evidence": [{"text": a["seen"], "page": None, "section": "", "file": a["file"]}] if a["seen"] else [],
                          "why": ["named by the assistant"], "sure": False, "score": 0.0, "broader": None, "count": a["count"], "files": [a["file"]] if a["file"] else [], "added": True})
    left = [t for t in left if key(t["name"]) not in have]
    return found + left, len(left)


def _row_id(name: str) -> str:
    # the same term has the same id in the list in between and in the one at the end: what was dealt with stays dealt with
    return hashlib.sha256(" ".join(name.lower().split()).encode("utf-8")).hexdigest()[:10]


def _handled(root: Path) -> set:
    try:
        return set(json.loads((_dir(root) / "handled.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def _note_handled(ids) -> None:
    root = Path(store.WORKSPACE.root)
    have = _handled(root) | {i for i in ids if i}
    wsmod.atomic_write(_dir(root) / "handled.json", json.dumps(sorted(have)).encode("utf-8"))


def _write_result(root: Path, found: list[dict], st: dict, per_file: list, partial: bool) -> None:
    gone = _handled(root)
    terms = [{"id": _row_id(t["name"]), "name": t["name"], "definition": t["definition"], "also": t["also"], "origin": t["origin"], "unsure": not t["definition"],
              "evidence": t["evidence"], "why": t["why"], "sure": t["sure"], "score": t["score"], "broader": t["broader"], "count": t["count"], "files": t["files"],
              "otherDefinitions": t.get("otherDefinitions") or [], "page": next((e.get("page") for e in t["evidence"] if e.get("page")), None),
              "dropped": bool(t.get("dropped")), "added": bool(t.get("added"))} for t in found]
    terms = [t for t in terms if t["id"] not in gone]
    d = _dir(root)
    d.mkdir(parents=True, exist_ok=True)
    wsmod.atomic_write(d / "result.json", json.dumps({"terms": terms, "made": now_iso(), "plain": bool(st.get("plain")), "files": [n for n, _ in per_file], "partial": partial}, ensure_ascii=False).encode("utf-8"))


# ---------------------------------------------------------------- the list to go through

def result() -> dict:
    """The terms of the batch, each compared with the vocabulary as it is now."""
    try:
        data = json.loads((_dir() / "result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"terms": [], "files": [], "plain": True}
    terms = assist_terms.compare([dict(t, **{"from": ""}) for t in data.get("terms") or []], use_model=False)
    order = {"clash": 0, "same": 1, "new": 2, "there": 3}
    terms.sort(key=lambda f: (order.get(f["match"]["kind"], 9), -(f.get("score") or 0), f["name"].lower()))
    st = _load()
    return {"terms": terms, "files": data.get("files") or [], "plain": bool(data.get("plain")), "made": data.get("made"), "partial": bool(data.get("partial")), "leftOut": st.get("leftOut") or 0, "skipped": st.get("skipped") or 0,
            "scanned": sum(f.get("scanned") or 0 for f in st["files"]), "pictures": sum(f.get("pictures") or 0 for f in st["files"]), "error": st.get("error"),
            "partly": [{"file": f["name"], "notes": f["notes"]} for f in st["files"] if f.get("notes")]}


def apply(items: list[dict]) -> dict:
    """What the user accepted goes into the vocabulary; those rows leave the list, the others wait."""
    new, alts, gone = [], [], set()
    for it in items or []:
        gone.add(it.get("id"))
        files = [str(x) for x in it.get("files") or []][:3]
        page = it.get("page")
        source = ", ".join(re.sub(r"\.[^.]+$", "", f) for f in files) + (f", p. {page}" if isinstance(page, int) and page > 0 and len(files) == 1 else "")
        if it.get("action") == "alt" and it.get("iri"):
            alts.append(it)
        elif it.get("action") == "add":
            new.append({"label": it.get("name"), "definition": it.get("definition") or "", "alt": it.get("also") or [], "source": source,
                        "note": None if it.get("origin") == "document" else assist_terms.NOTE})
    out = vocab.bring_in(new, None, "") if new else {"added": 0, "skipped": 0}
    # what a document said a term is a kind of is kept with the term, as a proposal for the taxonomy
    taxonomy.hint([(str(it.get("name") or ""), str(it.get("broader") or "")) for it in items or [] if it.get("action") == "add" and it.get("broader")])
    named = 0
    have = {t["iri"]: t for t in vocab.listing()["terms"]}
    for it in alts:
        t = have.get(it["iri"])
        if t:
            vocab.update(t["iri"], {"alt": sorted({*t["alt"], it.get("name") or "", *(it.get("also") or [])} - {""})})
            named += 1
    with _lock:
        path = _dir() / "result.json"
        _note_handled(gone)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data["terms"] = [t for t in data.get("terms") or [] if t.get("id") not in gone]
            wsmod.atomic_write(path, json.dumps(data, ensure_ascii=False).encode("utf-8"))
            left = sum(1 for t in data["terms"] if not t.get("dropped"))
        except (OSError, ValueError):
            left = 0
    return {**out, "named": named, "left": left}


def drop_rows(ids: list[str]) -> dict:
    """Rows the user does not want leave the list without being added."""
    with _lock:
        path = _dir() / "result.json"
        _note_handled(ids or [])
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"left": 0}
        data["terms"] = [t for t in data.get("terms") or [] if t.get("id") not in set(ids or [])]
        wsmod.atomic_write(path, json.dumps(data, ensure_ascii=False).encode("utf-8"))
        return {"left": len(data["terms"])}
