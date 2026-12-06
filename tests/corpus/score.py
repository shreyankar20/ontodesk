"""How well terms are found in the made-up documents: run `python -m tests.corpus.score` from the project folder."""
from __future__ import annotations

import re
import time

from ontodesk.core import docs, termfind, termscan

from . import ALSO_DE, ALSO_EN, DE, DEFINED_DE, DEFINED_EN, EN, GOLD_DE, GOLD_EN, NOT_TERMS_DE, NOT_TERMS_EN, docx, pdf

norm = lambda s: re.sub(r"[^a-zäöüß ]", "", s.lower()).strip()      # noqa: E731


def same(found: str, gold: str) -> bool:
    f, g = norm(found), norm(gold)
    return f == g or f.rstrip("s") == g or f == g + "e" or f == g + "en" or f == g + "n" or f + "e" == g


def measure(found: list[str], gold: list[str], bad: list[str]) -> dict:
    hit = [g for g in gold if any(same(f, g) for f in found)]
    right = [f for f in found if any(same(f, g) for g in gold)]
    return {"found": len(found), "recall": round(len(hit) / len(gold), 2), "precision": round(len(right) / max(1, len(found)), 2),
            "missed": [g for g in gold if g not in hit], "wrong": [f for f in found if f not in right], "bad": [b for b in bad if any(same(f, b) for f in found)]}


def run(show: bool = True) -> dict:
    out = {}
    for label, content, gold, bad, also, defined in (("en", EN, GOLD_EN, NOT_TERMS_EN, ALSO_EN, DEFINED_EN), ("de", DE, GOLD_DE, NOT_TERMS_DE, ALSO_DE, DEFINED_DE)):
        for kind, data in (("docx", docx(content)), ("pdf", pdf(content))):
            name = f"{label}.{kind}"
            blocks = docs.blocks_of(name, data)
            start = time.time()
            got = termscan.scan(blocks)["terms"]
            took = time.time() - start
            new = measure([t["name"] for t in got if not t["weak"]], gold, bad)
            tail = measure([t["name"] for t in got], gold, bad)
            sure = measure([t["name"] for t in got if t["sure"]], gold, bad)
            old = measure([c["name"] for c in termfind.candidates(docs.as_text(blocks), 80)], gold, bad)
            by = {norm(t["name"]): t for t in got}
            has_def = [d for d in defined if any(same(k, d) and t["definition"] for k, t in by.items())]
            has_also = [k for k, v in also.items() if any(same(n, k) and v in t["also"] for n, t in by.items())]
            out[name] = {"new": new, "tail": tail, "sure": sure, "old": old, "definitions": f"{len(has_def)}/{len(defined)}", "also": f"{len(has_also)}/{len(also)}", "seconds": round(took, 2)}
            if show:
                print(f"== {name}  ({took:.2f}s)")
                print(f"   old rules : recall {old['recall']:.2f}  precision {old['precision']:.2f}  ({old['found']} offered)")
                print(f"   new, all  : recall {new['recall']:.2f}  precision {new['precision']:.2f}  ({new['found']} offered)")
                print(f"   with tail : recall {tail['recall']:.2f}  precision {tail['precision']:.2f}  ({tail['found']} offered; the tail is only for a model to judge)")
                print(f"   new, sure : recall {sure['recall']:.2f}  precision {sure['precision']:.2f}  ({sure['found']} offered)")
                print(f"   definitions from the document {out[name]['definitions']}, other names {out[name]['also']}")
                print("   missed:", new["missed"])
                print("   wrong :", new["wrong"])
                print("   not-terms offered:", new["bad"], "| in the tail:", tail["bad"])
                print("   not defined:", [d for d in defined if d not in has_def])
    return out


if __name__ == "__main__":
    run()
