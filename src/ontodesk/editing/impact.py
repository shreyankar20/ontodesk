"""
What a change to a file affects, worked out by comparing the file before and after it.

The result is advice, never a refusal: the caller shows it and the user decides.

    breaks     things that are wrong after the change
                 - a term now points to a term that no workspace file describes
                 - a term is no longer described (or has lost its type) while others still point to it
    followUps  a second statement that normally goes with the one that changed, with the edit that would make it
                 - the other direction of a property that has an inverse: declared with owl:inverseOf, or
                   evident from the file, which writes the two properties together (almost) every time
                 - the mirror statement of a symmetric property, where the file writes both directions
    notes      things to be aware of
                 - other workspace files that mention a changed term

Statements are the viewer's tuples (subject, predicate, object-or-None, literal-or-None). Anonymous nodes are
left out of the comparison: their labels change on every read, and they have no meaning to other terms.
"""

from __future__ import annotations

RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
OWL = "http://www.w3.org/2002/07/owl#"
INVERSE_OF = OWL + "inverseOf"
SYMMETRIC = OWL + "SymmetricProperty"
MAX_NAMES = 8
PAIR_MIN = 5          # a pair kept by habit: at least this many statements of the property ...
PAIR_SHARE = 0.9      # ... and this share of them has the matching statement in the other direction


def namespace(iri: str) -> str:
    cut = max(iri.rfind("#"), iri.rfind("/"))
    return iri[:cut + 1] if cut >= 0 else iri


def _ground(tuples) -> set:
    return {t for t in tuples if not t[0].startswith("_:") and not (t[2] or "").startswith("_:")}


def analyse(before: list, after: list, others: dict, show) -> dict:
    """`others`: name -> statements of every other workspace file. `show(iri)` gives the short display name."""
    b, a = _ground(before), _ground(after)
    removed, added = b - a, a - b
    if not removed and not added:
        return {"breaks": [], "followUps": [], "notes": []}
    subj_before = {t[0] for t in before if not t[0].startswith("_:")}
    subj_after = {t[0] for t in after if not t[0].startswith("_:")}
    other_subjects = {t[0] for ts in others.values() for t in ts}
    local = {namespace(s) for s in subj_before | subj_after}        # the namespaces this file describes terms in
    links_after = {(t[0], t[1], t[2]) for t in a if t[2] is not None}
    used_predicates = {t[1] for t in a} | {t[1] for t in b}
    names = lambda items: ", ".join(show(x) for x in items[:MAX_NAMES]) + (f" and {len(items) - MAX_NAMES} more" if len(items) > MAX_NAMES else "")  # noqa: E731

    breaks, follow, notes = [], [], []

    # 1. a term now points to something nobody describes
    seen = set()
    for s_, p_, o_, lit in sorted(added, key=repr):
        if o_ is None or o_ in subj_after or o_ in other_subjects or namespace(o_) not in local or (s_, o_) in seen:
            continue
        seen.add((s_, o_))
        breaks.append({"kind": "missing", "term": o_, "text": f"{show(s_)} now points to {show(o_)}, which no workspace file describes. "
                       f"Create {show(o_)}, pick another term, or bring it back from an earlier version."})

    # 2. a term that others point to is no longer described, or has no type any more
    typed = lambda tuples, s: any(t[0] == s and t[1] == RDF_TYPE for t in tuples)  # noqa: E731
    for s_ in sorted({t[0] for t in removed}):
        gone = s_ not in subj_after
        untyped = not gone and typed(b, s_) and not typed(a, s_)
        if not (gone or untyped):
            continue
        refs = sorted({x for (x, _p, o_) in links_after if o_ == s_ and x != s_}
                      | {t[0] for ts in others.values() for t in ts if t[2] == s_ and not t[0].startswith("_:")})
        if refs:
            breaks.append({"kind": "referenced", "term": s_, "terms": refs[:50],
                           "text": f"{show(s_)} {'is no longer described' if gone else 'has no type any more'}, but {len(refs)} "
                                   f"{'term still points' if len(refs) == 1 else 'terms still point'} to it: {names(refs)}."})

    # 3. the other half of a pair
    inverse, symmetric = {}, set()
    for ts in [before, after, *others.values()]:
        for s_, p_, o_, lit in ts:
            if p_ == INVERSE_OF and o_ and not s_.startswith("_:") and not o_.startswith("_:"):
                inverse.setdefault(s_, o_)
                inverse.setdefault(o_, s_)
            elif p_ == RDF_TYPE and o_ == SYMMETRIC:
                symmetric.add(s_)
    # Pairs the file keeps by habit without declaring them: wherever it says  a P b  it also says  b Q a.
    links_before = {(t[0], t[1], t[2]) for t in b if t[2] is not None}
    between: dict = {}
    for s_, p_, o_ in links_before:
        between.setdefault((s_, o_), set()).add(p_)
    total: dict = {}
    together: dict = {}
    for s_, p_, o_ in links_before:
        if s_ == o_:
            continue
        total[p_] = total.get(p_, 0) + 1
        for q in between.get((o_, s_), ()):
            if q != p_:
                together[(p_, q)] = together.get((p_, q), 0) + 1
    habit = {}
    for (p_, q), n in together.items():
        if p_ not in inverse and total[p_] >= PAIR_MIN and n >= PAIR_SHARE * total[p_] and together.get((q, p_), 0) >= PAIR_SHARE * total.get(q, 0):
            habit[p_] = q
    declared = set(inverse)
    inverse.update(habit)
    both_ways = {p_ for (s_, p_, o_) in links_after if p_ in symmetric and (o_, p_, s_) in links_after and s_ != o_}
    both_ways |= {t[1] for t in b if t[2] is not None and t[1] in symmetric and (t[2], t[1], t[0], None) in b and t[0] != t[2]}

    def pair(op: str, s_: str, p_: str, o_: str, why: str) -> None:
        here = s_ in subj_after or op == "remove"
        item = {"kind": "pair", "text": f"{why}: {'add' if op == 'add' else 'remove'} {show(s_)} {show(p_)} {show(o_)}."}
        if here:
            item["ops"] = [{"op": op, "s": s_, "p": p_, "o": {"iri": o_}}]
        else:
            item["text"] += f" {show(s_)} is not written in this file, so that has to be done where it is."
        follow.append(item)

    for s_, p_, o_, lit in sorted(added, key=repr):
        if o_ is None or s_ == o_:
            continue
        q = inverse.get(p_)
        if q and q in used_predicates and (o_, q, s_) not in links_after:
            pair("add", o_, q, s_, f"{show(p_)} has the inverse {show(q)}, which this file also writes out" if p_ in declared
                 else f"This file writes {show(q)} wherever it writes {show(p_)}")
        if p_ in both_ways and (o_, p_, s_) not in links_after:
            pair("add", o_, p_, s_, f"{show(p_)} is symmetric and this file writes both directions")
    for s_, p_, o_, lit in sorted(removed, key=repr):
        if o_ is None or s_ == o_:
            continue
        q = inverse.get(p_)
        if q and (o_, q, s_) in links_after:
            pair("remove", o_, q, s_, f"The inverse statement of the one removed is still there ({show(p_)} / {show(q)})" if p_ in declared
                 else f"The matching {show(q)} statement is still there (this file writes it wherever it writes {show(p_)})")
        if p_ in symmetric and (o_, p_, s_) in links_after:
            pair("remove", o_, p_, s_, f"{show(p_)} is symmetric and the other direction is still there")

    # 4. other files that mention a changed term
    changed = sorted({t[0] for t in removed | added})
    for s_ in changed:
        files = sorted(name for name, ts in others.items() if any(t[0] == s_ or t[2] == s_ for t in ts))
        if files:
            notes.append({"kind": "otherFiles", "term": s_, "files": files,
                          "text": f"{show(s_)} also appears in {', '.join(files)}. Check that it still fits there."})
    return {"breaks": breaks, "followUps": follow, "notes": notes[:40]}
