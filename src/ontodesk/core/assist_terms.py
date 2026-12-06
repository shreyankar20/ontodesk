"""Reading a file for terms, with or without the assistant.

As much as possible is done before a model is asked. A document is read into its headings, paragraphs and tables,
parsed for its noun phrases, and searched for the definitions it gives itself (see `termscan`). Terms the document
defines need no model at all. The model, when one is on, gets only the phrases that are left, each with one or two
sentences it stands in, and answers per phrase: a term or not, and what it means. For a sheet it gets the column
names with a few of their values, never the rows.

The app then compares each term with the vocabulary: already there, the same thing under another name, the same
name with another meaning, or new. Nothing is added: the result is a list the user goes through."""

from __future__ import annotations

import difflib
import re
import threading

from ontodesk.core import assistant, docs, nlp, termfind, termscan, vocab
from ontodesk.core.store import ApiError, now_iso

SAMPLE_VALUES = 5
COLUMNS_PER_ASK = 20
CANDIDATES = 120              # at most this many phrases of a document are put to the model
PER_ASK = 10                  # phrases per question for a model on this computer
PER_ASK_LARGE = 20            # and for a service outside, whose models take more at once
SHORT_WORDS = 3000            # up to this many words a document is handed to an outside model whole, once per question
SHORT_CHARS = 24000
PER_IN_TEXT = 60              # phrases per question when the text goes with it
EVIDENCE = 2                  # sentences shown to the model per phrase
EVIDENCE_CHARS = 220
NOTE = "Suggested by the assistant"
_job = {"thread": None, "stop": False, "state": {"status": "none"}}

_SYSTEM = (
    "You help build a business vocabulary: the list of terms an organisation uses, each with a short definition. "
    "A term is a kind of thing, document, role, place, status, measure or process step that people talk about. "
    "It is not a single record, an identifier value, a date or a number. Write names in plain words, singular, "
    "with capital first letter, abbreviations spelled out when you are sure what they stand for. "
    "A definition is one plain sentence of at most 25 words that says what the term means in general. "
    "Never invent facts about the organisation. If you cannot tell what something means, keep its name as it is, "
    'leave the definition empty and set "unsure" to true. Write in the language of the text you are given. Answer with JSON only.')
_FORM = ('Answer in this form: {"terms": [{"name": "...", "definition": "...", "also": ["other names or abbreviations seen"], '
         '"from": "where you saw it", "unsure": false}]}')


def _ask_table(columns: list[dict]) -> str:
    lines = [f"- {c['name']}: {', '.join(c['sample']) if c['sample'] else '(empty)'}" + (f"  [{c['distinct']} different values]" if c.get("distinct") else "") for c in columns]
    return ("These are the columns of a table, each with a few of its values.\n" + "\n".join(lines) +
            "\n\nList the business terms this table is about. Usually each column stands for one term (name it in plain words; put the column name in \"also\" "
            "when it differs). Add a term for a column's values only when they are categories with few different values that are themselves kinds of things. "
            "Do not list single identifiers or codes as terms, and never guess what a code such as 07-ABC stands for: name the column instead. "
            "A column of free sentences describes records; it is not a term. In \"from\" give the column name.\n" + _FORM)


def _ask_candidates(cands: list[dict]) -> str:
    lines = [f"{i + 1}. {c['name']}" + (f" ({', '.join(c['also'])})" if c["also"] else "") + f"\n   seen in: {c['context']}" for i, c in enumerate(cands)]
    return ("These phrases were found in a document, each with a sentence it stands in.\n" + "\n".join(lines) +
            "\n\nFor each phrase that is a business term, give its name and a definition taken from how the document uses it. Leave out phrases that are everyday "
            "words, headings, or names of people. Keep the abbreviation in \"also\". In \"from\" give the number of the phrase.\n" + _FORM)


def _ask_phrases(cands: list[dict]) -> str:
    """A question about phrases the app found itself: the model only judges and defines, and answers by number."""
    lines = []
    for i, c in enumerate(cands):
        seen = " | ".join(e["text"][:EVIDENCE_CHARS] for e in c["evidence"][:EVIDENCE]) or "(no sentence)"
        lines.append(f"{i + 1}. {c['name']}" + (f" ({', '.join(c['also'][:2])})" if c["also"] else "") + f" :: {seen}")
    return ("Phrases found in one document, each with sentences it stands in:\n" + "\n".join(lines) +
            "\n\nFor every number: \"keep\" is true when the phrase is a term of the subject matter, false when it is an everyday word, a piece of a longer term, "
            "a name of a person or organisation, or a slip of the reader. For a kept phrase write its definition from what the sentences say; where they do not say "
            "what it is, leave the definition empty.\n"
            'Answer in this form, one entry per number: {"terms": [{"n": 1, "keep": true, "definition": "..."}]}')


def _ask_in_text(text: str, cands: list[dict]) -> str:
    """A short document given whole, once, with the phrases found in it as a list: the model judges and defines each
    from the text, and answers by number."""
    lines = [f"{i + 1}. {c['name']}" + (f" ({', '.join(c['also'][:2])})" if c["also"] else "") for i, c in enumerate(cands)]
    return ("A document:\n<<<\n" + text[:SHORT_CHARS] + "\n>>>\n\nPhrases found in it:\n" + "\n".join(lines) +
            "\n\nFor every number: \"keep\" is true when the phrase is a term of the subject matter, false when it is an everyday word, a piece of a longer term, "
            "a name of a person or organisation, a value filled into a form, or a slip of the reader. For a kept phrase write its definition from what the document "
            "says; where the document does not say what it is, leave the definition empty.\n"
            'Answer in this form, one entry per number: {"terms": [{"n": 1, "keep": true, "definition": "..."}]}')


def _key(text: str) -> str:
    return vocab._key(text)


def _tidy(raw, columns: list[dict] | None = None) -> list[dict]:
    """What the model answered, made safe: junk dropped, lengths capped. For a sheet, other names that are really
    values of the column, and terms made out of a column of sentences, are dropped too."""
    values = {_key(v) for c in columns or [] for v in c["sample"]}
    prose = {_key(c["name"]) for c in columns or [] if c.get("length", 0) >= 35}
    out = []
    for t in raw if isinstance(raw, list) else []:
        if not isinstance(t, dict):
            continue
        name = " ".join(str(t.get("name") or "").split()).strip("\"'“”.:;")[:80]
        name = name[:1].upper() + name[1:]
        if len(_key(name)) < 2 or len(name.split()) > 7:
            continue
        also = t.get("also") if isinstance(t.get("also"), list) else [t.get("also")] if t.get("also") else []
        also = [a for a in dict.fromkeys(" ".join(str(a).split())[:60] for a in also if a)
                if len(_key(a)) >= 3 and _key(a) != _key(name) and _key(a) not in values and not any(v.startswith(_key(a)) for v in values)][:6]
        if _key(str(t.get("from") or "")) in prose:
            continue
        definition = " ".join(str(t.get("definition") or "").split())[:400]
        out.append({"name": name, "definition": definition, "also": also, "from": " ".join(str(t.get("from") or "").split())[:120],
                    "unsure": bool(t.get("unsure")) or not definition})
    return out


def _merge(found: list[dict]) -> list[dict]:
    """The same term named in several answers becomes one."""
    by: dict[str, dict] = {}
    for t in found:
        keys = [_key(t["name"]), *(_key(a) for a in t["also"])]
        hit = next((by[k] for k in keys if k in by), None)
        if hit is None:
            by[keys[0]] = t
            continue
        hit["also"] = [a for a in dict.fromkeys([*hit["also"], *([t["name"]] if _key(t["name"]) != _key(hit["name"]) else []), *t["also"]]) if _key(a) != _key(hit["name"])][:8]
        if not hit["definition"] and t["definition"]:
            hit["definition"], hit["unsure"], hit["origin"] = t["definition"], t["unsure"], t.get("origin", "")
        if t["from"] and t["from"] not in hit["from"] and not hit.get("evidence"):
            hit["from"] = (hit["from"] + "; " + t["from"]).strip("; ")[:160]
    return list(by.values())


# ---------------------------------------------------------------- against the vocabulary

def _near(a: str, b: str) -> bool:
    ka, kb = _key(a), _key(b)
    return min(len(ka), len(kb)) >= 5 and difflib.SequenceMatcher(None, ka, kb).ratio() >= 0.88


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in {"the", "and", "for", "that", "with", "from", "which", "are", "has"}}


def _cos(a: list[float], b: list[float]) -> float:
    dot, na, nb = sum(x * y for x, y in zip(a, b)), sum(x * x for x in a) ** 0.5, sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def compare(found: list[dict], use_model: bool = True) -> list[dict]:
    """Each found term against the vocabulary: there (same name), same (the same thing under another name),
    clash (the same name, another meaning), or new."""
    have = vocab.listing()["terms"]
    names = {}
    for t in have:
        for n in [t["label"], *t["alt"]]:
            names.setdefault(_key(n), t)
    open_ones = []
    for f in found:
        hit = next((names[k] for k in [_key(f["name"]), *(_key(a) for a in f["also"])] if k in names), None)
        if hit is None:
            hit2 = next((t for t in have if _near(f["name"], t["label"])), None)
            f["match"] = {"kind": "same", "term": hit2["label"], "iri": hit2["iri"], "why": "nearly the same name"} if hit2 else {"kind": "new"}
            if hit2 is None:
                open_ones.append(f)
            continue
        if _key(hit["label"]) == _key(f["name"]):
            f["match"] = {"kind": "there", "term": hit["label"], "iri": hit["iri"], "definition": hit["definition"]}
        else:
            f["match"] = {"kind": "same", "term": hit["label"], "iri": hit["iri"], "why": "listed as another name"}
    # what is left: does a term of the vocabulary mean the same? Asked of the model, a few likely ones per term
    if use_model and open_ones and have:
        asks = []
        say = lambda name, definition: f"{name}: {definition}" if definition else name            # noqa: E731
        rows = assistant.embed([say(f["name"], f["definition"]) for f in open_ones] + [say(t["label"], t["definition"]) for t in have])
        for n, f in enumerate(open_ones):
            if rows:                                 # by meaning: the closest terms of the vocabulary
                mine, theirs = rows[n], rows[len(open_ones):]
                near = sorted(((_cos(mine, v), t) for v, t in zip(theirs, have)), key=lambda x: -x[0])[:4]
                likely = [t for score, t in near if score >= 0.6]
                f["_close"] = {t["iri"] for score, t in near if score >= 0.7}        # only these are close enough to be called the same thing
            else:                                    # by the words they share
                w = _words(f["name"] + " " + f["definition"])
                likely = sorted(have, key=lambda t: -len(w & _words(t["label"] + " " + t["definition"])))[:4]
                likely = [t for t in likely if w & _words(t["label"] + " " + t["definition"])]
                f["_close"] = {t["iri"] for t in likely if len(w & _words(t["label"] + " " + t["definition"])) >= 2}
            if likely:
                asks.append((f, likely))
        for i in range(0, len(asks), 12):
            if _job["stop"]:
                break
            part = asks[i:i + 12]
            text = "\n".join(f"{n + 1}. NEW: {f['name']}: {f['definition'] or '(no definition)'}\n   EXISTING: " + " | ".join(f"{t['label']}: {t['definition'] or '(no definition)'}" for t in likely)
                             for n, (f, likely) in enumerate(part))
            try:
                got = assistant.chat("You compare business terms. Two terms are the same only when they mean the same thing, not when they are merely related. Answer with JSON only.",
                                     text + '\n\nFor each numbered NEW term: is one of its EXISTING terms the very same thing under another name? Most are not: then leave "existing" empty. '
                                     'Answer {"same": [{"n": 1, "existing": "name of the existing term, or empty"}]}',
                                     max_tokens=400)
            except ApiError:
                break                                # the list still stands without this step
            for row in got.get("same") if isinstance(got.get("same"), list) else []:
                try:
                    f, likely = part[int(row.get("n")) - 1]
                except (TypeError, ValueError, IndexError):
                    continue
                hit = next((t for t in likely if _key(t["label"]) == _key(str(row.get("existing") or ""))), None)
                if hit and hit["iri"] in f.get("_close", ()):        # the model's yes counts only where the two are close by themselves
                    f["match"] = {"kind": "same", "term": hit["label"], "iri": hit["iri"], "why": "the assistant reads them as the same thing"}
    for f in found:
        f.pop("_close", None)
        m = f["match"]
        if m["kind"] == "there" and f["definition"] and m.get("definition") and len(_words(f["definition"]) & _words(m["definition"])) == 0 and len(_words(f["definition"])) >= 3:
            f["match"] = {**m, "kind": "clash"}      # the same name, and the two definitions share no word
    return found


# ---------------------------------------------------------------- the job

def _as_term(c: dict, definition: str = "", origin: str = "") -> dict:
    """A phrase of the scan in the form of the review list."""
    first = c["evidence"][0] if c["evidence"] else None
    where = "" if first is None else " · ".join(x for x in (f"p. {first['page']}" if first.get("page") else "", first.get("section") or "") if x)
    definition = definition or c["definition"]
    return {"name": c["name"], "definition": definition, "also": list(c["also"]), "from": (where + ": " if where else "") + (first["text"][:160] if first else ""),
            "unsure": not definition, "origin": origin or c["origin"], "evidence": c["evidence"], "why": c["why"], "sure": c["sure"], "score": c["score"],
            "broader": c.get("broader"), "page": first.get("page") if first else None, "count": c["count"]}


def _read_document(payload, state: dict, use_model: bool) -> list[dict]:
    """The terms of a document: what it defines itself, then what the model makes of the other phrases."""
    try:
        state["doing"] = "Reading the document"
        scan = termscan.scan(payload)
    except nlp.Missing:
        return _read_text_plainly(docs.as_text(payload), state, use_model)
    cands = scan["terms"]
    state.update({"language": scan["language"], "words": scan["words"], "candidates": len([c for c in cands if not c["weak"]])})
    found = [_as_term(c) for c in cands if c["definition"]]
    state["defined"] = len(found)
    open_ones = [c for c in cands if not c["definition"]]
    if not use_model:
        return found + [_as_term(c) for c in open_ones if not c["weak"]]
    local = assistant.settings()["mode"] == "local"
    if local:                                        # a small model on this computer is slow and keeps too much: it is not given the weak tail
        open_ones = [c for c in open_ones if not c["weak"]]
    # no more phrases than the document can hold: about one for every ten words, and of the weak ones at most as many as the others
    strong = [c for c in open_ones if not c["weak"]]
    open_ones = (strong + [c for c in open_ones if c["weak"]][:len(strong)])[:min(CANDIDATES, max(25, scan["words"] // 10))]
    # a short document is cheaper to hand over once, with the phrases as a bare list, than phrase by phrase with its
    # sentences: the sentences of a hundred phrases are several times the text itself
    whole = docs.as_text(payload) if not local and scan["words"] <= SHORT_WORDS else ""
    per = PER_ASK if local else PER_IN_TEXT if whole else PER_ASK_LARGE
    asks = [open_ones[i:i + per] for i in range(0, len(open_ones), per)]
    state.update({"total": len(asks) + 1, "asked": len(open_ones), "found": len(found), "whole": bool(whole)})
    judged: dict[str, dict] = {}
    try:
        for i, ask in enumerate(asks):
            if _job["stop"]:
                state["status"] = "stopped"
                break
            state.update({"done": i, "doing": f"Asking the model about phrases {i * per + 1} to {i * per + len(ask)} of {len(open_ones)}"})
            try:
                question = _ask_in_text(whole, ask) if whole else _ask_phrases(ask)
                got = assistant.chat(_SYSTEM, question, max_tokens=60 * len(ask) + 200).get("terms")
            except ApiError as err:
                if err.code != "llm_answer":
                    raise
                try:                                 # an answer that was not in the form asked for: once more, then this group goes without the model
                    got = assistant.chat(_SYSTEM, question, max_tokens=60 * len(ask) + 200).get("terms")
                except ApiError as again:
                    if again.code != "llm_answer":
                        raise
                    state["skipped"] = state.get("skipped", 0) + len(ask)
                    continue
            for row in got if isinstance(got, list) else []:
                try:
                    c = ask[int(row.get("n")) - 1]
                except (AttributeError, TypeError, ValueError, IndexError):
                    continue
                judged[c["key"]] = {"keep": row.get("keep") is not False, "definition": " ".join(str(row.get("definition") or "").split())[:400]}
            state["found"] = len(found) + sum(1 for j in judged.values() if j["keep"])
    except ApiError as err:                          # the model failed part-way: what is there still stands
        state.update({"status": "failed", "error": err.detail})
    # what the model kept, with its definition; what it was never asked about stays, when the scan thought well of it
    for c in open_ones:
        j = judged.get(c["key"])
        if j is None:
            if not c["weak"]:
                found.append(_as_term(c))
        elif j["keep"]:
            found.append({**_as_term(c, j["definition"], "assistant" if j["definition"] else ""), "sure": True})
    state["left_out"] = sum(1 for j in judged.values() if not j["keep"])
    return found


def _read_text_plainly(text: str, state: dict, use_model: bool) -> list[dict]:
    """Without the language parts: glossary lines, and phrases found by plain rules, defined by the model in small groups."""
    found: list[dict] = []
    try:
        found += [{"name": t["label"], "definition": t["definition"], "also": list(t["alt"]), "from": "a glossary line", "unsure": False, "origin": "document"} for t in vocab._from_text(text)["terms"]]
    except ApiError:
        pass
    known = {_key(f["name"]) for f in found}
    cands = [c for c in termfind.candidates(text, 60) if _key(c["name"]) not in known]
    state["candidates"] = len(cands)
    if not use_model:
        return found + [{"name": c["name"][:1].upper() + c["name"][1:], "definition": "", "also": c["also"], "from": c["context"][:160], "unsure": True, "origin": ""} for c in cands]
    asks = [cands[i:i + PER_ASK] for i in range(0, len(cands), PER_ASK)]
    state["total"] = len(asks) + 1
    for i, ask in enumerate(asks):
        if _job["stop"]:
            state["status"] = "stopped"
            break
        state.update({"done": i, "doing": f"Reading part {i + 1} of {len(asks)}"})
        got = _tidy(assistant.chat(_SYSTEM, _ask_candidates(ask)).get("terms"))
        for t in got:                                # the sentence it was found in says more than the number the model gave back
            hit = next((c for c in ask if _key(c["name"]) == _key(t["name"])), None) or next((c for n, c in enumerate(ask) if t["from"].strip(". ") == str(n + 1)), None)
            if hit:
                t["from"] = hit["context"][:120]
                t["also"] = list(dict.fromkeys([*t["also"], *hit["also"]]))
            t["origin"] = "assistant" if t["definition"] else ""
        found += got
        state["found"] = len(_merge([dict(f) for f in found]))
    return found


def _run(kind: str, payload, name: str, state: dict, use_model: bool = True) -> None:
    found: list[dict] = []
    try:
        if kind == "table":
            cols = [{"name": c, "sample": payload["facts"][c]["sample"][:SAMPLE_VALUES], "distinct": payload["facts"][c]["distinct"], "length": payload["facts"][c]["length"]} for c in payload["columns"]]
            asks = [_ask_table(cols[i:i + COLUMNS_PER_ASK]) for i in range(0, len(cols), COLUMNS_PER_ASK)]
            state["total"] = len(asks) + 1
            for i, ask in enumerate(asks):
                if _job["stop"]:
                    state["status"] = "stopped"
                    break
                state.update({"done": i, "doing": f"Reading part {i + 1} of {len(asks)}"})
                found += [{**t, "origin": "assistant" if t["definition"] else ""} for t in _tidy(assistant.chat(_SYSTEM, ask).get("terms"), cols)]
                state["found"] = len(_merge([dict(f) for f in found]))
        else:
            # the file is read here, not before the job starts: a scan takes a few seconds a page
            state["doing"] = "Reading the file"
            blocks = docs.blocks_of(name, payload)
            words = sum(len(b["text"].split()) + sum(len(c.split()) for r in b.get("rows") or [] for c in r) for b in blocks)
            if not words:
                raise ApiError(422, "empty", "That file has no text.")
            pages = max((b["page"] or 0 for b in blocks), default=0)
            scanned = len({b["page"] for b in blocks if b.get("scan")})
            pictures = sum(1 for b in blocks if b.get("picture"))
            state.update({"about": f"{words:,} words" + (f", {pages} pages" if pages else ""), "scanned": scanned, "pictures": pictures})
            found = _read_document(blocks, state, use_model)
        found = _merge(found)
        if state["status"] == "running":
            state.update({"done": max(0, state.get("total", 1) - 1), "doing": "Comparing with your vocabulary"})
            found = compare(found, use_model=use_model)
            state["status"] = "done"
        else:
            found = compare(found, use_model=False)
    except ApiError as err:
        state.update({"status": "failed", "error": err.detail})
        found = compare(_merge(found), use_model=False) if found else []
    except Exception as err:                         # noqa: BLE001  (a job must end with a message, whatever went wrong)
        state.update({"status": "failed", "error": str(err).splitlines()[0][:300]})
    order = {"clash": 0, "same": 1, "new": 2, "there": 3}
    state.update({"terms": sorted(found, key=lambda f: (order.get(f["match"]["kind"], 9), -(f.get("score") or 0), f["name"].lower())), "doing": None, "finished": now_iso(), "done": state.get("total", 0)})


def start(name: str, data: bytes, plain: bool = False) -> dict:
    """Read a file (or pasted text) for terms. Runs in the background. `plain` reads without the assistant: what the
    document itself says, and the phrases that look like terms."""
    if _job["thread"] and _job["thread"].is_alive():
        raise ApiError(409, "running", "A file is still being read. Stop it first.")
    s = assistant.settings()
    low = name.lower()
    table = low.endswith((".csv", ".tsv", ".xlsx", ".xlsm"))
    if not plain or table:
        if s["mode"] == "off" or not s["model"]:
            raise ApiError(409, "llm_off", "Switch the assistant on and choose a model first.")
    if table:
        kind, payload = "table", vocab._from_table(name, data)
        about = f"{len(payload['columns'])} columns, {len(payload['rows'])} rows"
    else:
        if not data.strip():
            raise ApiError(422, "empty", "That file has no text.")
        kind, payload = "text", data                 # read inside the job
        about = f"{max(1, len(data) // 1024):,} KB"
    state = {"status": "running", "file": name, "kind": kind, "about": about, "model": "" if plain else s["model"], "plain": plain, "done": 0, "total": 1, "doing": "Starting", "found": 0, "terms": [],
             "error": None, "started": now_iso(), "finished": None, "candidates": 0, "defined": 0, "asked": 0, "left_out": 0, "scanned": 0, "pictures": 0, "skipped": 0, "whole": False, "outside": (not plain) and s["mode"] in assistant.EXTERNAL}
    _job.update({"stop": False, "state": state})
    _job["thread"] = threading.Thread(target=_run, args=(kind, payload, name, state, not plain), daemon=True, name="ontodesk-assist")
    _job["thread"].start()
    return state


def status() -> dict:
    return _job["state"]


def stop() -> dict:
    _job["stop"] = True
    return _job["state"]


def wait(timeout: float = 120) -> None:
    if _job["thread"]:
        _job["thread"].join(timeout)


def apply(items: list[dict], source: str = "") -> dict:
    """What the user accepted: a new term (a draft, marked as suggested), or another name for a term that is there."""
    new, alts = [], []
    for it in items or []:
        if it.get("action") == "alt" and it.get("iri"):
            alts.append(it)
        elif it.get("action") == "add":
            page = it.get("page")
            where = ", ".join(x for x in (source, f"p. {page}" if isinstance(page, int) and page > 0 else "") if x)
            # what the document says itself is taken as it is; everything else is marked as suggested, to be looked at
            new.append({"label": it.get("name"), "definition": it.get("definition") or "", "alt": it.get("also") or [], "source": where, "note": None if it.get("origin") == "document" else NOTE})
    out = vocab.bring_in(new, None, source) if new else {"added": 0, "skipped": 0}
    named = 0
    have = {t["iri"]: t for t in vocab.listing()["terms"]}
    for it in alts:
        t = have.get(it["iri"])
        if t:
            vocab.update(t["iri"], {"alt": sorted({*t["alt"], it.get("name") or "", *(it.get("also") or [])} - {""})})
            named += 1
    return {**out, "named": named}
