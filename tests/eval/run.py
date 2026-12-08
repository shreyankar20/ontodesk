"""How well terms are found in real, public documents: `uv run --extra data python -m tests.eval.run` from the project folder.

The documents (`sources.json`) are fetched into `tests/eval/.cache/`, which is not part of the project. What counts as
right stands in `gold/`, one list per document (see `gold/GUIDE.md`).

Two sets. The working set may be looked at while the term finding is improved. The locked set is run with `--locked`
at milestones, and only its numbers are shown: a change that helps the working set and not the locked one was fitted
to the test.

Each document is measured stage by stage, so it is clear where a term is lost:
    read       the term stands in the text the app got out of the file
    candidate  the app saw it as a phrase at all
    offered    it is among the terms proposed (not ranked out, not cut off by the limit)
    meaning    the document defines it and the app took the definition over
What is missed and what is wrongly offered is sorted into kinds and counted.

`--save` keeps the numbers as the baseline (`baseline.json`); `--check` compares a run with it and fails when the
total did not rise or a document dropped by more than two points (or by more than one term, where its list is short).

Rules alone are measured, as the app runs them before any model is asked. Nothing is sent anywhere but the requests
that fetch the documents. A benchmark set up on this computer only (`local_benchmark.py`, not part of the project) is
measured as well with `--benchmark`."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

from ontodesk.core import docs, nlp, termscan

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache"
BASELINE = HERE / "baseline.json"
AGENT = "OntoDeskTermEval/1.0 (local measuring script)"
DE_ENDS = ("ern", "en", "er", "es", "e", "n", "s")
_UMLAUT = str.maketrans({"ä": "a", "ö": "o", "ü": "u"})
MARGIN = 0.02                 # a document may lose this much on one measure, or one term if that is more, before a change is turned down
EVERYDAY = 4.2                # a single word at least this common in ordinary language (see nlp.zipf) is an everyday word
_REFERENCE = re.compile(r"\d|doi|isbn|issn|https?|www\.|\.[a-z]{2,4}\b|[\[\]{}@]", re.I)
MISSED = ("not read", "not seen as a phrase", "ranked out")
WRONG = ("reference or number", "term with extra words", "piece of a term", "everyday word", "other")


def fetch(url: str, to: Path) -> bytes:
    if not to.is_file():
        to.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=120) as r:   # noqa: S310
            to.write_bytes(r.read())
    return to.read_bytes()


def key(text: str, lang: str) -> str:
    """A term as it is compared: lower case, without quotes and hyphens, each word without its plural or case ending."""
    words = re.sub(r"[^\w ]", " ", text.lower().replace("-", " ").replace("’", "'").replace("'s", "")).split()
    out = []
    for w in words:
        if lang == "en":                                  # resources → resource, libraries → library, classes → class
            if len(w) > 4 and w.endswith("ies"):
                w = w[:-3] + "y"
            elif len(w) > 4 and w.endswith(("sses", "xes", "ches", "shes")):
                w = w[:-2]
            elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
                w = w[:-1]
        else:                                             # Kataloge, Katalogen, Katalogs → Katalog; Rechtsgüter → Rechtsgut
            w = w.translate(_UMLAUT)
            for end in DE_ENDS:
                if len(w) - len(end) >= 4 and w.endswith(end):
                    w = w[: -len(end)]
                    break
        out.append(w)
    return " ".join(out)


def gold_of(path: Path, lang: str) -> dict:
    out = {"defined": {}, "term": {}, "optional": {}}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        term, kind, *rest = line.split("\t")
        forms = {key(f, lang) for f in [term, *(rest[0].split("|") if rest else [])] if f.strip()}
        forms.discard("")
        if kind in out and forms:
            out[kind][term.strip()] = forms
    return out


def _inside(small: list[str], big: list[str]) -> bool:
    return any(big[i:i + len(small)] == small for i in range(len(big) - len(small) + 1))


def kind_of_wrong(name: str, lang: str, forms: list[list[str]]) -> str:
    """Why a phrase that is not in the list was probably offered."""
    if _REFERENCE.search(name):
        return WRONG[0]
    words = key(name, lang).split()
    if any(len(f) < len(words) and (len(f) > 1 or len(words) > 1) and _inside(f, words) for f in forms):
        return WRONG[1]
    if any(len(f) > len(words) and _inside(words, f) for f in forms):
        return WRONG[2]
    if len(words) == 1 and nlp.zipf(name, lang) >= EVERYDAY:
        return WRONG[3]
    return WRONG[4]


def judge(offered: list[dict], gold: dict, lang: str) -> dict:
    """`offered`: what the app proposes, each with its name, other names and definition."""
    keys = [({key(t["name"], lang), *[key(a, lang) for a in t["also"]]}, t) for t in offered]
    need = {**gold["defined"], **gold["term"]}
    hit = {g for g, forms in need.items() if any(forms & k for k, _ in keys)}
    fine = list({**need, **gold["optional"]}.values())
    wrong = [t["name"] for k, t in keys if not any(forms & k for forms in fine)]
    meaning = {g for g, forms in gold["defined"].items() if any(forms & k and t["definition"] for k, t in keys)}
    n = len(offered)
    found, right = len(hit) / max(1, len(need)), (n - len(wrong)) / max(1, n)
    return {"n": n, "hit": hit, "wrong": wrong, "meaning": meaning, "found": found, "right": right, "f1": 2 * found * right / max(1e-9, found + right)}


def with_model(blocks: list[dict], gold: dict, lang: str) -> dict:
    """The same document as the app reads it with the assistant on: the model is asked about the phrases the document
    does not define, keeps or drops each and gives a meaning. Uses the service set up in the app's state folder."""
    from ontodesk.core import assist_terms
    state: dict = {}
    start = time.time()
    terms = [t for t in assist_terms._read_document(blocks, state, True) if not t.get("dropped")]      # what it left out is shown apart, not offered
    took = time.time() - start
    as_judged = lambda ts: judge([{"name": t["name"], "also": t.get("also") or [], "definition": t.get("definition") or ""} for t in ts], gold, lang)      # noqa: E731
    j = as_judged(terms)
    defined = set(gold["defined"])
    by_model = sum(1 for t in terms if t.get("origin") == "assistant")
    quoted = as_judged([t for t in terms if t.get("origin") == "document"])["meaning"]      # defined terms whose meaning is the document's own words
    named = [t for t in terms if t.get("added")]
    named_right = len(as_judged(named)["hit"])
    return {"m_found": j["found"], "m_right": j["right"], "m_f1": j["f1"], "m_n": j["n"], "m_hit": len(j["hit"]), "m_meaning": len(j["meaning"]),
            "m_meaning_share": len(j["meaning"]) / len(defined) if defined else None, "m_seconds": took, "m_asked": state.get("asked", 0), "m_questions": max(0, state.get("total", 1) - 1),
            "m_left_out": state.get("left_out", 0), "m_defined_by_model": by_model, "m_quoted": len(quoted), "m_named": len(named), "m_named_right": named_right, "m_failed": state.get("error") or ("" if state.get("status") != "failed" else "failed"), "m_skipped": state.get("skipped", 0)}


def document(spec: dict, model: bool = False) -> dict:
    data = fetch(spec["url"], CACHE / spec["file"])
    changed = hashlib.sha256(data).hexdigest() != spec["sha256"]
    if spec.get("pages"):                                 # a long document is measured on the pages its list was drawn up for
        from pypdf import PdfReader, PdfWriter
        first, last = spec["pages"]
        reader, writer = PdfReader(io.BytesIO(data)), PdfWriter()
        for i in range(first - 1, last):
            writer.add_page(reader.pages[i])
        buf = io.BytesIO()
        writer.write(buf)
        data = buf.getvalue()
    lang = spec["lang"]
    start = time.time()
    blocks = docs.blocks_of(spec["file"], data)
    read = time.time() - start
    start = time.time()
    terms = termscan.scan(blocks)["terms"]
    scan = time.time() - start
    every = termscan.scan(blocks, limit=100000)["terms"]      # all the app saw as a phrase, however weak and however many
    gold = gold_of(HERE / "gold" / spec["gold"], lang)
    need = {**gold["defined"], **gold["term"]}
    text = f" {key(docs.as_text(blocks), lang)} "
    in_text = {g for g, forms in need.items() if any(f" {f} " in text for f in forms)}
    offered = judge([t for t in terms if not t["weak"]], gold, lang)
    candidate = judge(every, gold, lang)["hit"]
    sure = judge([t for t in terms if t["sure"]], gold, lang)
    missed = {}
    for g in sorted(set(need) - offered["hit"]):
        why = MISSED[0] if g not in in_text and g not in candidate else MISSED[1] if g not in candidate else MISSED[2]
        missed.setdefault(why, []).append(g)
    forms = [f.split() for group in ({**need, **gold["optional"]}).values() for f in group]
    wrong = {}
    for name in offered["wrong"]:
        wrong.setdefault(kind_of_wrong(name, lang, forms), []).append(name)
    defined = set(gold["defined"])
    extra = with_model(blocks, gold, lang) if model else {}
    return {**extra, "id": spec["id"], "set": spec["set"], "lang": lang, "kind": spec.get("kind", ""), "changed": changed, "words": len(text.split()), "read_s": read, "scan_s": scan,
            "need": len(need), "in_text": len(in_text | candidate), "candidate": len(candidate), "hit": len(offered["hit"]), "n": offered["n"],
            "found": offered["found"], "right": offered["right"], "f1": offered["f1"], "sure_found": sure["found"], "sure_right": sure["right"],
            "defined": len(defined), "meaning": len(offered["meaning"]), "meaning_share": len(offered["meaning"]) / len(defined) if defined else None,
            "no_meaning": {"term not offered": sorted(defined - offered["hit"]), "offered without its meaning": sorted((defined & offered["hit"]) - offered["meaning"])},
            "missed": missed, "wrong": wrong}


def total(rows: list[dict]) -> dict:
    """One figure per set of documents: each document counts the same, however long it is."""
    if not rows:
        return {}
    mean = lambda xs: sum(xs) / max(1, len(xs))      # noqa: E731
    with_defs = [r["meaning_share"] for r in rows if r["meaning_share"] is not None]
    out = {"found": mean([r["found"] for r in rows]), "right": mean([r["right"] for r in rows]), "f1": mean([r["f1"] for r in rows]), "meaning": mean(with_defs),
           "read": sum(r["in_text"] for r in rows) / max(1, sum(r["need"] for r in rows)), "candidate": sum(r["candidate"] for r in rows) / max(1, sum(r["need"] for r in rows))}
    out["score"] = (out["f1"] + out["meaning"]) / 2
    return out


def slim(r: dict) -> dict:
    return {k: (round(r[k], 4) if isinstance(r[k], float) else r[k]) for k in ("set", "found", "right", "f1", "meaning_share", "need", "in_text", "candidate", "hit", "n", "defined", "meaning")}


def check(rows: list[dict], base: dict) -> list[str]:
    """What speaks against keeping a change, compared with the baseline."""
    against = []
    for s in sorted({r["set"] for r in rows}):
        now, before = total([r for r in rows if r["set"] == s]), base.get("total", {}).get(s)
        if before and now["score"] <= before["score"] + 1e-9:
            against.append(f"{s} set: the total did not rise ({before['score'] * 100:.1f} → {now['score'] * 100:.1f})")
    for r in rows:
        b = base.get("documents", {}).get(r["id"])
        if not b:
            continue
        for what, label, of in (("found", "terms found", "need"), ("right", "right proposals", "n"), ("meaning_share", "definitions", "defined")):
            # two points, or one term where the list is so short that one term is more than that
            allowed = max(MARGIN, 1 / max(1, min(r[of], b.get(of) or r[of]))) + 1e-3      # the baseline is kept to four places
            if r[what] is not None and b.get(what) is not None and r[what] < b[what] - allowed:
                name = r["id"] if r["set"] == "work" else f"a locked document ({r['lang']}, {r['kind']})"
                against.append(f"{name}: {label} fell from {b[what] * 100:.0f}% to {r[what] * 100:.0f}%")
    return against


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--locked", action="store_true", help="also run the locked set (numbers only, never its terms)")
    ap.add_argument("--only", action="append", help="one document of the working set by its id (may be given several times)")
    ap.add_argument("--lists", action="store_true", help="print what was missed and wrongly offered in the working set, by kind")
    ap.add_argument("--save", action="store_true", help="keep this run's numbers as the baseline")
    ap.add_argument("--check", action="store_true", help="compare with the baseline; fail when the total did not rise or a document dropped")
    ap.add_argument("--model", action="store_true", help="also read each document with the assistant, as set up in the app's state folder (ONTODESK_STATE_DIR); sends the documents to that service")
    ap.add_argument("--benchmark", action="store_true", help="also measure on the benchmark set up on this computer, if there is one")
    ap.add_argument("--domain", action="append", help="one field of that benchmark (may be given several times)")
    args = ap.parse_args(argv)
    spec = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
    pct = lambda x: "   –" if x is None else f"{x * 100:3.0f}%"      # noqa: E731
    rows = []
    print(f"{'document':30} {'':4} {'found':>6} {'right':>6} {'F1':>5} {'meaning':>9} | {'need':>4} {'read':>5} {'cand.':>5} {'offered':>7} | {'sure f/r':>10} | {'sec':>5}")
    for d in spec["documents"]:
        if (d["set"] == "locked" and not args.locked) or (args.only and d["id"] not in args.only):
            continue
        if not (HERE / "gold" / d["gold"]).is_file():
            print(f"{d['id'][:30]:30} has no term list yet")
            continue
        r = document(d, args.model)
        rows.append(r)
        label = r["id"] if r["set"] == "work" else f"locked · {r['lang']} {r['kind']}"
        defs = f"{r['meaning']}/{r['defined']}" if r["defined"] else "–"
        print(f"{label[:30]:30} {r['lang']:4} {pct(r['found']):>6} {pct(r['right']):>6} {r['f1']:5.2f} {defs:>9} | {r['need']:>4} {r['in_text']:>5} {r['candidate']:>5} {r['hit']:>7} | "
              f"{pct(r['sure_found'])}/{pct(r['sure_right'])} | {r['read_s'] + r['scan_s']:5.1f}" + ("  (changed since its list was drawn up)" if r["changed"] else ""))
        if args.lists and r["set"] == "work":
            for why, items in r["missed"].items():
                print(f"   missed, {why}: {', '.join(items)}")
            for why, items in r["wrong"].items():
                print(f"   wrong, {why}: {', '.join(items[:60])}")
            for why, items in r["no_meaning"].items():
                if items:
                    print(f"   no meaning, {why}: {', '.join(items)}")
    print()
    totals = {}
    for s in ("work", "locked"):
        mine = [r for r in rows if r["set"] == s]
        if not mine:
            continue
        t = totals[s] = total(mine)
        print(f"{s + ' set, ' + str(len(mine)) + ' documents':30}      {pct(t['found']):>6} {pct(t['right']):>6} {t['f1']:5.2f} {pct(t['meaning']):>9} |      {pct(t['read']):>5} {pct(t['candidate']):>5}         |   total {t['score'] * 100:.1f}")
        for title, kinds, field in (("missed", MISSED, "missed"), ("wrongly offered", WRONG, "wrong")):
            counts = {k: sum(len(r[field].get(k, [])) for r in mine) for k in kinds}
            whole = sum(counts.values())
            print(f"   {title} ({whole}): " + ", ".join(f"{k} {v} ({v * 100 // max(1, whole)}%)" for k, v in counts.items()))
        gaps = {k: sum(len(r["no_meaning"][k]) for r in mine) for k in ("term not offered", "offered without its meaning")}
        print(f"   definitions not taken over ({sum(gaps.values())}): " + ", ".join(f"{k} {v}" for k, v in gaps.items()))
    if args.model:
        print()
        print(f"{'with the assistant':30} {'':4} {'found':>6} {'right':>6} {'F1':>5} {'meaning':>9} {'its own':>7} | {'offered':>7} {'asked':>6} {'left out':>8} {'named':>7} {'written by it':>13} {'questions':>9} {'sec':>5}")
        for r in rows:
            label = r["id"] if r["set"] == "work" else f"locked · {r['lang']} {r['kind']}"
            defs = f"{r['m_meaning']}/{r['defined']}" if r["defined"] else "–"
            print(f"{label[:30]:30} {r['lang']:4} {pct(r['m_found']):>6} {pct(r['m_right']):>6} {r['m_f1']:5.2f} {defs:>9} {r['m_quoted']:>7} | {r['m_n']:>7} {r['m_asked']:>6} {r['m_left_out']:>8} "
                  f"{str(r['m_named_right']) + '/' + str(r['m_named']):>7} {r['m_defined_by_model']:>13} "
                  f"{r['m_questions']:>9} {r['m_seconds']:5.0f}" + (f"  ({r['m_failed']})" if r["m_failed"] else "") + (f"  ({r['m_skipped']} phrases not answered)" if r["m_skipped"] else ""))
        for s in ("work", "locked"):
            mine = [r for r in rows if r["set"] == s]
            if mine:
                mean = lambda k: sum(r[k] for r in mine if r[k] is not None) / max(1, sum(r[k] is not None for r in mine))      # noqa: E731
                print(f"{s + ' set, rules alone':30}      {pct(mean('found')):>6} {pct(mean('right')):>6} {mean('f1'):5.2f} {pct(mean('meaning_share')):>9}")
                print(f"{s + ' set, with the assistant':30}      {pct(mean('m_found')):>6} {pct(mean('m_right')):>6} {mean('m_f1'):5.2f} {pct(mean('m_meaning_share')):>9} |  "
                      f"{sum(r['m_questions'] for r in mine)} questions, {sum(r['m_seconds'] for r in mine):.0f} s; of {sum(r['defined'] for r in mine)} defined terms {sum(r['m_quoted'] for r in mine)} carry the document's own words; "
                      f"the model named {sum(r['m_named'] for r in mine)} terms the list lacked, {sum(r['m_named_right'] for r in mine)} of them expected")
    result = {"documents": {r["id"]: slim(r) for r in rows}, "total": {s: {k: round(v, 4) for k, v in t.items()} for s, t in totals.items()}}
    code = 0
    if args.check:
        if not BASELINE.is_file():
            print("\nNo baseline yet: run with --save first.")
            code = 1
        else:
            against = check(rows, json.loads(BASELINE.read_text(encoding="utf-8")))
            print("\nAgainst the baseline: " + ("better, and no document dropped." if not against else "not to be kept as it is."))
            for line in against:
                print("   " + line)
            code = 1 if against else 0
    if args.save:
        if args.only:
            print("\nNot saved: a baseline needs the whole set.")
        else:
            kept = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.is_file() else {"documents": {}, "total": {}}
            kept["documents"].update(result["documents"])       # a run without --locked leaves the locked numbers as they were
            kept["total"].update(result["total"])
            BASELINE.write_text(json.dumps(kept, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            print(f"\nBaseline saved ({', '.join(result['total'])}).")
    if args.benchmark:
        try:
            from .local_benchmark import benchmark
        except ImportError:
            print("\nNo benchmark is set up on this computer.")
        else:
            benchmark(args.domain, args.locked, args.save, args.check)
    (CACHE / "last.json").write_text(json.dumps(rows, indent=1, default=list), encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
