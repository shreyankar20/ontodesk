"""Candidate terms in a text, found by rules, without a language model.

Three things point at a term: an abbreviation given with its long form, a phrase written with capital letters
that comes back, and a phrase of two or three words that the text repeats. Each candidate comes with a sentence
it stands in, so that whoever defines it (a person, or the assistant) has its context."""

from __future__ import annotations

import re
from collections import Counter

_STOP = set("""a an the and or but nor of in on at to for from by with without within into onto over under as is are was were be been being this that these those it its
their there here which who whom whose what when where why how not no yes can could may might must shall should will would do does did done has have had having if then
than so such each every any all some more most less least other another same own per via about above after again against before below between both during further
once only out up down off very also etc eg ie we you they he she our your his her them us i me my new use used using see please note e g following based according""".split())
_ABBR_AFTER = re.compile(r"\b((?:[A-Za-z][\w\-]*[ \t]+){1,5}[A-Za-z][\w\-]*)[ \t]*\([ \t]*([A-Z][A-Z0-9&\-]{1,9})[ \t]*\)")
_ABBR_BEFORE = re.compile(r"\b([A-Z][A-Z0-9&\-]{1,9})[ \t]*\([ \t]*((?:[A-Za-z][\w\-]*[ \t]*){1,6})\)")
_CAPS = re.compile(r"(?<![.!?]\s)(?<!^)\b((?:[A-Z][a-z][\w\-]*)(?:\s+(?:of|and|for|the|to|in)\s+[A-Z][a-z][\w\-]*|\s+[A-Z][a-z][\w\-]*){0,3})\b", re.M)
_WORD = re.compile(r"[A-Za-z][A-Za-z\-]{1,}")


def _initials(long: str, short: str) -> bool:
    """Does `short` abbreviate `long`: it starts with the same letter, and its letters come in that order in the long form."""
    letters, want = re.sub(r"[^A-Z]", "", long.upper()), re.sub(r"[^A-Z]", "", short.upper())
    if not letters or not want or letters[0] != want[0] or len(want) > len(long.split()) + 2:
        return False
    at = 0
    for ch in want:
        at = letters.find(ch, at) + 1
        if at == 0:
            return False
    return True


def _sentence(text: str, at: int) -> str:
    start = max(text.rfind(".", 0, at), text.rfind("\n", 0, at)) + 1
    ends = [e for e in (text.find(".", at), text.find("\n", at)) if e != -1]
    return " ".join(text[start:(min(ends) + 1 if ends else len(text))].split())[:260]


def candidates(text: str, limit: int = 60) -> list[dict]:
    """The most likely terms of a text, strongest first: {name, also, count, context, why}."""
    found: dict[str, dict] = {}
    key = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())          # noqa: E731

    def note(name: str, at: int, why: str, weight: int, also: str | None = None):
        name = " ".join(name.split())
        k = key(name)
        if len(k) < 3 or k in _STOP:
            return
        c = found.setdefault(k, {"name": name, "also": [], "count": 0, "context": _sentence(text, at), "why": why, "score": 0})
        c["count"] += 1
        c["score"] += weight
        if also and also not in c["also"]:
            c["also"].append(also)

    for m in _ABBR_AFTER.finditer(text):
        long, short = m.group(1).strip(), m.group(2)
        words = long.split()
        for n in range(len(words) - 1, -1, -1):      # the long form is the fewest last words that the abbreviation fits
            if _initials(" ".join(words[n:]), short):
                note(" ".join(words[n:]), m.start(), "an abbreviation with its long form", 8, short)
                break
    for m in _ABBR_BEFORE.finditer(text):
        if _initials(m.group(2), m.group(1)):
            note(m.group(2).strip(), m.start(), "an abbreviation with its long form", 8, m.group(1))
    for m in _CAPS.finditer(text):
        phrase = m.group(1)
        if len(phrase.split()) >= 2 or (len(phrase) > 3 and phrase.lower() not in _STOP):
            note(phrase, m.start(), "written with capitals", 2 if len(phrase.split()) >= 2 else 1)
    # phrases of two and three words that come back
    words = [(m.group(0), m.start()) for m in _WORD.finditer(text)]
    lower = [w.lower() for w, _ in words]
    grams: Counter = Counter()
    first: dict[tuple, int] = {}
    for n in (2, 3):
        for i in range(len(words) - n + 1):
            g = tuple(lower[i:i + n])
            if g[0] in _STOP or g[-1] in _STOP or any(len(w) < 3 for w in g) or words[i + n - 1][1] - words[i][1] > 60:
                continue
            grams[g] += 1
            first.setdefault(g, words[i][1])
    for g, n in grams.items():
        if n >= 3:
            k = key(" ".join(g))
            if k in found:
                found[k]["score"] += n
            else:
                note(" ".join(g), first[g], f"comes back {n} times", n)
                found[k]["count"] = n
    out = [c for c in found.values() if c["score"] >= 2 or c["also"]]
    # a phrase that only ever stands inside a longer candidate adds nothing
    names = sorted(out, key=lambda c: -len(c["name"]))
    kept = []
    for c in names:
        if not any(key(c["name"]) != key(k["name"]) and f" {c['name'].lower()} " in f" {k['name'].lower()} " and k["count"] >= c["count"] for k in kept):
            kept.append(c)
    kept.sort(key=lambda c: (-c["score"], c["name"].lower()))
    return [{k: v for k, v in c.items() if k != "score"} for c in kept[:limit]]
