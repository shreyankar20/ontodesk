"""
Editing engine: plans span edits on a Turtle text, applies them, and verifies the result.

Triples are tuples `(s, p, o | None, literal | None)` with literal = (value, lang, datatype-or-"")
and blank nodes keyed "_:…", the same shape the viewer's parser produces.

Nothing here writes to disk. `apply_ops(text, base, ops)` returns the new text plus what changed, or
raises EditError; the caller keeps the new text only if no error was raised.
"""

from __future__ import annotations

from collections import Counter
import hashlib

from ontodesk.editing import turtle_cst as cst


class EditError(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail


# --------------------------------------------------------------------------
# Canonical form: ground triples as a set, blank-node structures as a multiset of hashes
# --------------------------------------------------------------------------
def _h(*parts: str) -> str:
    return hashlib.blake2b("\x1f".join(parts).encode("utf-8", "surrogatepass"), digest_size=12).hexdigest()


def _lit_key(lit: tuple) -> str:
    return "L" + _h(lit[0], lit[1].lower(), lit[2])


def canonical(tuples) -> tuple[set, Counter]:
    """(ground triples, blank-structure signatures).

    A blank node's signature hashes everything reachable from it, so two texts have equal canonical
    forms exactly when they state the same triples up to renaming blank nodes (exact for tree-shaped
    blank structures, i.e. `[ … ]` and `( … )`; shared or cyclic blank nodes use colour refinement,
    which distinguishes everything an edit could plausibly produce).
    """
    ground: set = set()
    out: dict[str, list[tuple]] = {}      # blank subject -> [(p, o, lit)]
    inc: dict[str, list[tuple]] = {}      # blank object  -> [(s, p)]
    for s, p, o, lit in tuples:
        sb = s.startswith("_:")
        ob = o is not None and o.startswith("_:")
        if not sb and not ob:
            ground.add((s, p, o, lit))
            continue
        if sb:
            out.setdefault(s, []).append((p, o, lit))
            if ob:
                out.setdefault(o, out.get(o, []))
        if ob:
            inc.setdefault(o, []).append((s, p))
            out.setdefault(o, out.get(o, []))
    blanks = set(out) | set(inc)
    sigs: Counter = Counter()
    if not blanks:
        return ground, sigs

    # tree-shaped: every blank referenced at most once, and reachable from a root
    tree_ok = {b for b in blanks if len(inc.get(b, ())) <= 1}
    roots = [b for b in blanks if not any(s.startswith("_:") for s, _ in inc.get(b, ()))]
    hashes: dict[str, str] = {}
    bad: set[str] = set()                 # blanks in a non-tree structure
    for root in roots:
        stack, order, seen = [root], [], set()
        ok = True
        while stack:
            b = stack.pop()
            if b in seen:
                ok = False
                continue
            seen.add(b)
            order.append(b)
            if b not in tree_ok:
                ok = False
            for _, o, _lit in out.get(b, ()):
                if o is not None and o.startswith("_:"):
                    stack.append(o)
        if not ok:
            bad |= seen
            continue
        for b in reversed(order):         # children before parents
            parts = []
            for p, o, lit in out.get(b, ()):
                if lit is not None:
                    parts.append(p + " " + _lit_key(lit))
                elif o.startswith("_:"):
                    parts.append(p + " B" + hashes[o])
                else:
                    parts.append(p + " I" + o)
            hashes[b] = _h(*sorted(parts))
        ref = inc.get(root)
        sigs[("ref", ref[0][0], ref[0][1], hashes[root]) if ref else ("top", hashes[root])] += 1
    bad |= blanks - set(hashes) - bad     # cycles with no root
    bad -= {b for b in hashes if b not in bad}
    if bad:
        colour = {}
        for b in bad:
            parts = [p + " " + _lit_key(lit) if lit is not None else p + " I" + o
                     for p, o, lit in out.get(b, ()) if lit is not None or not o.startswith("_:")]
            parts += ["<" + p + " " + s for s, p in inc.get(b, ()) if not s.startswith("_:")]
            colour[b] = _h(*sorted(parts))
        for _ in range(min(len(bad), 40)):
            nxt = {}
            for b in bad:
                parts = [colour[b]]
                parts += [">" + p + " " + colour.get(o, hashes.get(o, "?")) for p, o, lit in out.get(b, ())
                          if lit is None and o.startswith("_:")]
                parts += ["<" + p + " " + colour.get(s, hashes.get(s, "?")) for s, p in inc.get(b, ())
                          if s.startswith("_:")]
                nxt[b] = _h(*sorted(parts))
            if len(set(nxt.values())) == len(set(colour.values())):
                colour = nxt
                break
            colour = nxt
        for b in bad:
            sigs[("shared", colour[b])] += 1
    return ground, sigs


def same_graph(a, b) -> bool:
    return canonical(a) == canonical(b)


# --------------------------------------------------------------------------
# Planning span edits
# --------------------------------------------------------------------------
import re  # noqa: E402

from ontodesk.editing import turtle_write as tw  # noqa: E402

OWL = "http://www.w3.org/2002/07/owl#"
ANN_SOURCE, ANN_PROP, ANN_TARGET = OWL + "annotatedSource", OWL + "annotatedProperty", OWL + "annotatedTarget"
_HEADER_STYLE = re.compile(r"^###  \S", re.M)


def norm_lit(o: dict) -> tuple:
    lit = o.get("lit") if isinstance(o, dict) else None
    if not isinstance(lit, dict) or not isinstance(lit.get("v"), str):
        raise EditError("bad_request", "Only literal values can be edited here (expected {lit: {v, lang, dt}}).")
    lang = (lit.get("lang") or "").strip().lower()
    dt = (lit.get("dt") or "").strip()
    if lang or dt == cst.XSD_STRING:
        dt = ""
    return (lit["v"], lang, dt)


def norm_obj(o: dict) -> tuple:
    """A statement's value: ("iri", address) for another term, or ("lit", (value, lang, datatype)) for text."""
    if isinstance(o, dict) and isinstance(o.get("iri"), str) and o["iri"]:
        if o["iri"].startswith("_:"):
            raise EditError("bad_request", "Anonymous nodes can't be edited here yet.")
        return ("iri", o["iri"])
    return ("lit", norm_lit(o))


def _tuple(s: str, p: str, val: tuple) -> tuple:
    return (s, p, val[1], None) if val[0] == "iri" else (s, p, None, val[1])


def _write_obj(val: tuple, prefixes: dict, base: str) -> str:
    return tw.write_iri(val[1], prefixes, base) if val[0] == "iri" else tw.write_literal(val[1], prefixes, base)


def _eol(text: str) -> str:
    return "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"


def _indent_to(doc: cst.Document, pos: int) -> str:
    """Whitespace that reaches the column of `pos` (tabs kept, other characters become spaces)."""
    line = doc.text[doc.line_start(pos):pos]
    return "".join(c if c in " \t" else " " for c in line)


def _occurrences(doc: cst.Document, s: str, p: str, val: tuple) -> list[tuple]:
    kind, value = val
    out = []
    for st in doc.by_subject.get(s, ()):
        for po in st.pos:
            if po.verb.key == p:
                for i, obj in enumerate(po.objects):
                    if (obj.kind == "lit" and obj.lit == value) if kind == "lit" else (obj.kind == "iri" and obj.key == value):
                        out.append((st, po, i))
    return out


def _axiom_annotated(doc: cst.Document, s: str, p: str, val: tuple) -> bool:
    lit = val[1]
    for st in doc.statements:
        if st.kind != "triples" or st.subject.kind == "iri":
            continue
        got = {}
        # `[ a owl:Axiom ; … ] .` keeps its statements inside the brackets; `_:x a owl:Axiom ; … .` after the subject
        for po in list(st.subject.pos) + list(st.pos):
            if po.verb.key in (ANN_SOURCE, ANN_PROP, ANN_TARGET) and po.objects:
                o = po.objects[0]
                got[po.verb.key] = o.lit if o.kind == "lit" else o.key
        if got.get(ANN_SOURCE) == s and got.get(ANN_PROP) == p and got.get(ANN_TARGET) == lit:
            return True
    return False


def _whole_lines(doc: cst.Document, a: int, b: int) -> tuple[int, int] | None:
    """Widen [a, b) to full lines when nothing else shares them."""
    text = doc.text
    ls = doc.line_start(a)
    if text[ls:a].strip():
        return None
    nl = text.find("\n", b)
    le = len(text) if nl < 0 else nl + 1
    if text[b:le].strip():
        return None
    return ls, le


def _remove_one(doc: cst.Document, st: cst.Stmt, po: cst.PO, i: int) -> list[tuple]:
    obj = po.objects[i]
    if len(po.objects) > 1:                        # one of several objects: drop it and one comma
        a, b = (po.objects[i - 1].end, obj.end) if i > 0 else (obj.start, po.objects[1].start)
        if doc.has_comment(a, b):
            comma = po.commas[i - 1] if i > 0 else po.commas[0]
            return [(comma[0], comma[1], ""), (obj.start, obj.end, "")]
        return [(a, b, "")]
    if len(st.pos) > 1:                            # the only object of its predicate: drop the predicate
        k = st.pos.index(po)
        if doc.has_comment(po.verb.start, po.end):
            raise EditError("unsupported_layout", "There is a comment inside this statement; edit it in the file.")
        if k + 1 < len(st.pos):
            a, b = po.verb.start, st.pos[k + 1].verb.start
            sep = po.semis[0]
        else:
            a, b = st.pos[k - 1].end, po.end
            sep = st.pos[k - 1].semis[-1]
        if doc.has_comment(a, b):
            return [(po.verb.start, po.end, ""), (sep[0], sep[1], "")]
        return [(a, b, "")]
    return _remove_statement(doc, st)


def _remove_statement(doc: cst.Document, st: cst.Stmt) -> list[tuple]:
    """Remove a whole statement, its "###  <iri>" header line and one blank line."""
    text = doc.text
    a, b = st.start, st.end
    lines = _whole_lines(doc, a, b)
    if lines is None:
        return [(a, b, "")]
    a, b = lines
    prev_end = a
    prev_start = doc.line_start(max(0, a - 1)) if a > 0 else 0
    prev = text[prev_start:prev_end]
    if a > 0 and prev.lstrip().startswith("#") and st.subject.key in prev:
        a = prev_start
    before_blank = a == 0 or not text[doc.line_start(max(0, a - 1)):a].strip()
    nl = text.find("\n", b)
    after = text[b:len(text) if nl < 0 else nl + 1]
    if before_blank and b < len(text) and not after.strip():
        b += len(after)
    return [(a, b, "")]


def _ensure_prefix(doc: cst.Document, iri: str) -> list[tuple]:
    """Declare a well-known prefix if `iri` would otherwise have to be written in full."""
    if not iri or tw.split_pname(iri, doc.prefixes):
        return []
    declared = {st.name for st in doc.statements if st.kind == "prefix"}
    for pfx, ns in tw.WELL_KNOWN.items():
        if iri.startswith(ns) and len(iri) > len(ns) and pfx not in declared and ns not in doc.prefixes.values():
            directives = [st for st in doc.statements if st.kind == "prefix"]
            eol = _eol(doc.text)
            if directives:
                last = directives[-1]
                line = f"PREFIX {pfx}: <{ns}>" if last.sparql_style else f"@prefix {pfx}: <{ns}> ."
                nl = doc.text.find("\n", last.end)
                at = len(doc.text) if nl < 0 else nl + 1
                return [(at, at, (eol if nl < 0 else "") + line + eol)]
            return [(0, 0, f"@prefix {pfx}: <{ns}> ." + eol)]
    return []


def _plan_add(doc: cst.Document, base: str, s: str, p: str, val: tuple) -> list[tuple]:
    is_lit = val[0] == "lit"
    text = doc.text
    eol = _eol(text)
    stmts = doc.by_subject.get(s, [])
    multi_line = lambda st: "\n" in text[st.start:st.end]  # noqa: E731
    for st in stmts:                               # the predicate already exists: one more object
        for po in st.pos:
            if po.verb.key != p:
                continue
            term = _write_obj(val, st.prefixes, base)
            last = po.objects[-1]
            sep = None
            if len(po.objects) > 1:
                gap = text[po.objects[-2].end:last.start]
                if not doc.has_comment(po.objects[-2].end, last.start):
                    sep = gap
            if sep is None:
                sep = (" ," + eol + _indent_to(doc, po.objects[0].start)) if multi_line(st) else " , "
            return [(last.end, last.end, sep + term)]
    if stmts:
        # a new predicate goes into the block that already holds the same sort of statement: text values
        # next to the other annotations, relations next to the other relations (files often keep them apart)
        st = max(stmts, key=lambda x: sum(1 for po in x.pos for o in po.objects if (o.kind == "lit") == is_lit))
        use_a = text.count(" a ") >= text.count("rdf:type")
        piece = tw.write_verb(p, st.prefixes, base, use_a) + " " + _write_obj(val, st.prefixes, base)
        pos = st.pos
        for i in range(1, len(pos)):               # keep predicates in a stable order: a pure one-line insertion
            if pos[i].verb.key > p and pos[i - 1].semis:
                a, b = pos[i - 1].semis[-1][1], pos[i].verb.start
                gap = text[a:b] if not doc.has_comment(a, b) else eol + _indent_to(doc, pos[i].verb.start)
                return [(pos[i].verb.start, pos[i].verb.start, piece + " ;" + gap)]
        last = pos[-1]
        if len(pos) > 1 and pos[-2].semis and not doc.has_comment(pos[-2].semis[-1][1], last.verb.start):
            gap = text[pos[-2].semis[-1][1]:last.verb.start]
        else:
            gap = (eol + _indent_to(doc, pos[0].verb.start)) if (multi_line(st) or len(pos) == 1) else " "
        if last.semis:
            at = last.semis[-1][1]
            return [(at, at, gap + piece + " ;")]
        return [(last.end, last.end, " ;" + gap + piece)]
    # nothing about this subject in the file yet: a new block at the end, in the file's style
    prefixes = doc.prefixes
    block = tw.write_iri(s, prefixes, base) + " " + tw.write_verb(p, prefixes, base, text.count(" a ") >= text.count("rdf:type")) \
        + " " + _write_obj(val, prefixes, base) + " ." + eol
    head = ("###  " + s + eol) if _HEADER_STYLE.search(text) else ""
    lead = "" if not text or text.endswith("\n") else eol
    if text.strip() and not text.rstrip(" \t").endswith(("\n\n", "\r\n\r\n")):
        lead += eol
    return [(len(text), len(text), lead + head + block)]


def apply_edits(text: str, edits: list[tuple]) -> str:
    edits = sorted(edits, key=lambda e: (e[0], e[1]))
    for (_, b1, _), (a2, _, _) in zip(edits, edits[1:]):
        if a2 < b1:
            raise EditError("internal", "overlapping edits")
    for a, b, new in reversed(edits):
        text = text[:a] + new + text[b:]
    return text


def apply_op(text: str, base: str, op: dict) -> tuple[str, list[tuple], list[tuple]]:
    """Apply one operation. Returns (new text, removed triples, added triples)."""
    try:
        doc = cst.Document(text, base)
    except cst.TurtleSyntaxError as err:
        raise EditError("unsupported_layout", f"This file can't be edited here: {err}") from err
    kind, s, p = op.get("op"), op.get("s"), op.get("p")
    if not isinstance(s, str) or not s or s.startswith("_:"):
        raise EditError("bad_request", "An operation needs the IRI of a term.")
    if kind == "create":
        return _create(doc, text, base, s, op)
    if kind == "delete":
        return _delete(doc, text, base, s)
    if kind == "rename":
        return _rename(doc, text, base, s, op.get("to"))
    if not isinstance(p, str):
        raise EditError("bad_request", "An operation needs a subject IRI and a predicate IRI.")
    try:
        need = lambda v: v[1] if v[0] == "iri" else v[1][2]   # the address a value needs a prefix for  # noqa: E731
        if kind == "add":
            val = norm_obj(op.get("o"))
            if _occurrences(doc, s, p, val):
                raise EditError("exists", "That statement is already there.")
            if val == ("iri", s) and p in (cst.RDF + "type",):
                raise EditError("bad_request", "A term can't be its own type.")
            pre = _ensure_prefix(doc, p) + _ensure_prefix(doc, need(val))
            if pre:                                 # declare the prefix first, then plan against the new text
                text = apply_edits(text, pre[:1])
                return _chain(text, base, op, [], [])
            return apply_edits(text, _plan_add(doc, base, s, p, val)), [], [_tuple(s, p, val)]
        if kind in ("remove", "replace"):
            old = norm_obj(op.get("o") if kind == "remove" else op.get("old"))
            occ = _occurrences(doc, s, p, old)
            if not occ:
                raise EditError("not_found", "That statement is not in this file (it may have changed or live in another file).")
            if _axiom_annotated(doc, s, p, old):
                raise EditError("axiom_annotation", "This statement has annotations of its own (owl:Axiom); editing those comes in a later version.")
            if kind == "replace":
                new = norm_obj(op.get("new"))
                if new == old:
                    raise EditError("exists", "Nothing to change.")
                if _occurrences(doc, s, p, new):
                    raise EditError("exists", "The new value is already there.")
                pre = _ensure_prefix(doc, need(new))
                if pre:
                    return _chain(apply_edits(text, pre[:1]), base, op, [], [])
                edits = [(o.start, o.end, _write_obj(new, st.prefixes, base))
                         for st, po, i in occ for o in [po.objects[i]]]
                return apply_edits(text, edits), [_tuple(s, p, old)], [_tuple(s, p, new)]
            # remove every occurrence, one at a time (each removal changes the positions of the rest)
            for _ in range(len(occ) + 1):
                st, po, i = occ[0]
                text = apply_edits(text, _remove_one(doc, st, po, i))
                doc = cst.Document(text, base)
                occ = _occurrences(doc, s, p, old)
                if not occ:
                    return text, [_tuple(s, p, old)], []
            raise EditError("internal", "could not remove every occurrence")
    except tw.WriteError as err:
        raise EditError("bad_request", str(err)) from err
    raise EditError("bad_request", f"Unknown operation {kind!r}.")


def _chain(text: str, base: str, op: dict, removed: list, added: list) -> tuple[str, list[tuple], list[tuple]]:
    t, r, a = apply_op(text, base, op)[:3]
    return t, removed + r, added + a


# --------------------------------------------------------------------------
# Whole-term operations: create, delete, rename
# --------------------------------------------------------------------------
_IRI_OK = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:[^\s<>\"{}|\\^`]+$")


def check_iri(iri) -> str:
    if not isinstance(iri, str) or not _IRI_OK.match(iri):
        raise EditError("bad_request", "That is not a usable IRI: it needs a scheme (such as https:) and no spaces or < > \" { } | \\ ^ `.")
    return iri


def _mentions(doc: cst.Document, iri: str) -> list[cst.Node]:
    """Every place in the text where `iri` is written (as subject, predicate or value, also inside brackets)."""
    out: list[cst.Node] = []

    def node(n: cst.Node) -> None:
        if n.kind == "iri":
            if n.key == iri and doc.text[n.start:n.end] != "a":
                out.append(n)
        elif n.kind == "anon":
            pos(n.pos)
        elif n.kind == "list":
            for item in n.items:
                node(item)

    def pos(groups: list[cst.PO]) -> None:
        for po in groups:
            node(po.verb)
            for obj in po.objects:
                node(obj)

    for st in doc.statements:
        if st.kind == "triples":
            node(st.subject)
            pos(st.pos)
    return out


def _create(doc: cst.Document, text: str, base: str, s: str, op: dict) -> tuple:
    """A new term: {op: create, s, statements: [{p, o}, …]}. All its statements go into one new block."""
    check_iri(s)
    if doc.by_subject.get(s):
        raise EditError("exists", "A term with that IRI is already in this file.")
    stmts = op.get("statements")
    if not isinstance(stmts, list) or not stmts:
        raise EditError("bad_request", "A new term needs at least one statement, such as its type.")
    added: list[tuple] = []
    for item in stmts:
        if not isinstance(item, dict) or not isinstance(item.get("p"), str):
            raise EditError("bad_request", "Each statement of a new term needs a predicate and a value.")
        text, _, a = apply_op(text, base, {"op": "add", "s": s, "p": item["p"], "o": item.get("o")})[:3]
        added += a
    return text, [], added


def _delete(doc: cst.Document, text: str, base: str, s: str) -> tuple:
    """Remove everything the file says about `s` itself. Statements of other terms that point to it stay."""
    if not doc.by_subject.get(s):
        raise EditError("not_found", "This file has no statements about that term (it may have changed or live in another file).")
    for _ in range(len(doc.by_subject[s]) + 1):
        st = doc.by_subject[s][0]
        text = apply_edits(text, _remove_statement(doc, st))
        doc = cst.Document(text, base)
        if not doc.by_subject.get(s):
            return text, [], [], ("drop", s)
    raise EditError("internal", "could not remove every statement of the term")


def _rename(doc: cst.Document, text: str, base: str, old: str, new) -> tuple:
    """Write `new` wherever `old` is written. The statements stay the same apart from that name."""
    check_iri(new)
    if new == old:
        raise EditError("exists", "That is already its name.")
    if doc.by_subject.get(new):
        raise EditError("exists", "A term with the new IRI is already in this file; renaming would merge the two.")
    found = _mentions(doc, old)
    if not found:
        raise EditError("not_found", "That term is not written in this file.")
    by_stmt = {}
    for st in doc.statements:
        if st.kind == "triples":
            by_stmt[(st.start, st.end)] = st
    edits = []
    for n in found:
        st = next(v for (a, b), v in by_stmt.items() if a <= n.start < b)
        try:
            edits.append((n.start, n.end, tw.write_iri(new, st.prefixes, base)))
        except tw.WriteError as err:
            raise EditError("bad_request", str(err)) from err
    return apply_edits(text, edits), [], [], ("rename", old, new)


def _drop_term(tuples: list[tuple], s: str) -> list[tuple]:
    """`tuples` without the statements of `s` and without the anonymous structures only `s` reaches."""
    gone, todo = {s}, [s]
    by_subject: dict[str, list[tuple]] = {}
    for t in tuples:
        by_subject.setdefault(t[0], []).append(t)
    while todo:
        for t in by_subject.get(todo.pop(), ()):
            if t[2] is not None and t[2].startswith("_:") and t[2] not in gone:
                gone.add(t[2])
                todo.append(t[2])
    return [t for t in tuples if t[0] not in gone]


def _rename_in(tuples: list[tuple], old: str, new: str) -> list[tuple]:
    sub = lambda x: new if x == old else x  # noqa: E731
    return [(sub(t[0]), sub(t[1]), sub(t[2]) if t[2] is not None else None, t[3]) for t in tuples]


def verify(old_tuples, new_tuples, removed: list[tuple], added: list[tuple]) -> None:
    """The new text must state exactly the old triples, minus `removed`, plus `added`."""
    g_old, b_old = canonical(old_tuples)
    g_new, b_new = canonical(new_tuples)
    rem, add = set(removed), set(added)
    if not rem <= g_old:
        raise EditError("verify_failed", "A statement to remove was not present.")
    if g_new != (g_old - rem) | add:
        extra, missing = g_new - ((g_old - rem) | add), ((g_old - rem) | add) - g_new
        raise EditError("verify_failed", f"The edit would have changed other statements ({len(extra)} unexpected, {len(missing)} lost); nothing was changed.")
    if b_new != b_old:
        raise EditError("verify_failed", "The edit would have changed an anonymous structure; nothing was changed.")


def apply_ops(text: str, base: str, ops: list[dict], parse) -> dict:
    """Apply operations in order and verify against `parse(text) -> tuples` (the reference parser)."""
    if not ops:
        raise EditError("bad_request", "No operations given.")
    new, removed, added = text, [], []
    expected = None                      # the statements before the edit, adjusted for whole-term operations
    for op in ops:
        new, r, a, *whole = apply_op(new, base, op)
        if whole:                        # delete / rename: what "the same statements as before" means changes
            if expected is None:
                expected = list(parse(text))
            if whole[0][0] == "drop":
                fn = lambda ts, w=whole[0]: _drop_term(ts, w[1])                 # noqa: E731
            else:
                fn = lambda ts, w=whole[0]: _rename_in(ts, w[1], w[2])           # noqa: E731
            expected, removed, added = fn(expected), fn(removed), fn(added)
        # an add that cancels an earlier remove (or the reverse) nets out
        for t in r:
            added.remove(t) if t in added else removed.append(t)
        for t in a:
            removed.remove(t) if t in removed else added.append(t)
    try:
        new_tuples = parse(new)
    except Exception as err:
        raise EditError("verify_failed", f"The edited text would not be valid Turtle ({err}); nothing was changed.") from err
    verify(expected if expected is not None else parse(text), new_tuples, removed, added)
    first = next((i for i, (x, y) in enumerate(zip(text, new)) if x != y), min(len(text), len(new)))
    return {"text": new, "removed": removed, "added": added, "line": text.count("\n", 0, first)}
