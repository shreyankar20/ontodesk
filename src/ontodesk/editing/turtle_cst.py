"""
Concrete syntax tree for Turtle, with exact character spans.

The editor never re-serialises a file. It changes text by splicing at the spans recorded here
(`new = old[:a] + replacement + old[b:]`), so everything it does not touch stays byte-identical:
layout, comments, prefix spellings, literal lexical forms.

`Document(text, base)` tokenises the whole text and parses every statement into a small tree:

    Stmt(kind="triples", subject=Node, pos=[PO(verb=Node, objects=[Node…], commas=[span…], semis=[span…])])
    Stmt(kind="prefix" | "base", …)

Each Node knows its span and its resolved value (`key` for IRIs / blank labels, `lit` for literals,
`pos` for `[ … ]`, `items` for `( … )`). `Stmt.triples()` turns a statement back into the same tuple
shape the viewer's parser uses, which lets a harness check this parser against Oxigraph.

This is deliberately strict: anything it does not understand raises, and the caller treats the
statement (or the file) as not editable. It must never guess.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
XSD = "http://www.w3.org/2001/XMLSchema#"
RDF_TYPE, RDF_FIRST, RDF_REST, RDF_NIL = RDF + "type", RDF + "first", RDF + "rest", RDF + "nil"
XSD_STRING = XSD + "string"


class TurtleSyntaxError(ValueError):
    def __init__(self, message: str, pos: int = -1):
        super().__init__(message)
        self.pos = pos


class Unsupported(TurtleSyntaxError):
    """Valid input this editor does not handle (e.g. RDF-star)."""


_ESC = r"\\[_~.\-!$&'()*+,;=/?#@%]"
_PLX = rf"(?:%[0-9A-Fa-f]{{2}}|{_ESC})"
TOKEN = re.compile(
    rf"""
  (?P<ws>[ \t\r\n]+)
 |(?P<comment>\#[^\n\r]*)
 |(?P<star><<|>>|\{{\||\|\}})
 |(?P<iri><(?:[^\x00-\x20<>"{{}}|^`\\]|\\u[0-9A-Fa-f]{{4}}|\\U[0-9A-Fa-f]{{8}})*>)
 |(?P<str>\"\"\"(?:(?:\"|\"\")?(?:[^\"\\]|\\.))*\"\"\"
        |'''(?:(?:'|'')?(?:[^'\\]|\\.))*'''
        |\"(?:[^\"\\\n\r]|\\.)*\"
        |'(?:[^'\\\n\r]|\\.)*')
 |(?P<lang>@[A-Za-z]+(?:-[A-Za-z0-9]+)*)
 |(?P<dtmark>\^\^)
 |(?P<bnode>_:[\w](?:[\w.\-\u00b7]*[\w\-\u00b7])?)
 |(?P<num>[+-]?(?:\d+\.\d*[eE][+-]?\d+|\.\d+[eE][+-]?\d+|\d+[eE][+-]?\d+|\d*\.\d+|\d+))
 |(?P<pname>(?:[^\W\d_](?:[\w.\-\u00b7]*[\w\-\u00b7])?)?:
            (?:(?:[\w:]|{_PLX})(?:(?:[\w.\-:\u00b7]|{_PLX})*(?:[\w\-:\u00b7]|{_PLX}))?)?)
 |(?P<kw>[A-Za-z]+)
 |(?P<punct>[.;,\[\]()])
""",
    re.X | re.S,
)
_STR_ESC = re.compile(r"\\(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}|.)", re.S)
_STR_MAP = {"t": "\t", "b": "\b", "n": "\n", "r": "\r", "f": "\f", '"': '"', "'": "'", "\\": "\\"}
_IRI_ESC = re.compile(r"\\u([0-9A-Fa-f]{4})|\\U([0-9A-Fa-f]{8})")
_LOCAL_ESC = re.compile(r"\\([_~.\-!$&'()*+,;=/?#@%])")
_ABS_IRI = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")


def tokenize(text: str) -> list[tuple[str, int, int]]:
    toks: list[tuple[str, int, int]] = []
    pos, n, match = 0, len(text), TOKEN.match
    while pos < n:
        m = match(text, pos)
        if m is None or m.end() == pos:
            raise TurtleSyntaxError(f"unexpected character {text[pos]!r}", pos)
        toks.append((m.lastgroup, pos, m.end()))
        pos = m.end()
    return toks


def unescape_string(body: str) -> str:
    def rep(m: re.Match) -> str:
        e = m.group(1)
        if e[0] in "uU" and len(e) > 1:
            return chr(int(e[1:], 16))
        if e in _STR_MAP:
            return _STR_MAP[e]
        raise TurtleSyntaxError(f"bad string escape \\{e}")
    return _STR_ESC.sub(rep, body) if "\\" in body else body


def resolve_iri(rel: str, base: str) -> str:
    """Resolve an IRI reference the way the RDF parsers do (empty fragment and empty reference kept)."""
    if "\\" in rel:
        rel = _IRI_ESC.sub(lambda m: chr(int(m.group(1) or m.group(2), 16)), rel)
    if _ABS_IRI.match(rel) or not base:
        return rel
    if rel.startswith("#"):
        return base.split("#", 1)[0] + rel
    if rel == "":
        return base.split("#", 1)[0]
    return urljoin(base, rel)


class Node:
    """kind: 'iri' | 'blank' (labelled _:x) | 'anon' ([ … ]) | 'list' (( … )) | 'lit'."""

    __slots__ = ("kind", "start", "end", "key", "lit", "pos", "items")

    def __init__(self, kind: str, start: int, end: int, key: str | None = None, lit: tuple | None = None):
        self.kind, self.start, self.end, self.key, self.lit = kind, start, end, key, lit
        self.pos: list[PO] = []
        self.items: list[Node] = []

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Node({self.kind}, {self.start}:{self.end}, {self.key or self.lit})"


class PO:
    """One `verb object, object…` group. commas[i] separates objects[i] and objects[i+1];
    semis are the ';' tokens that follow this group (normally one, none for the last group)."""

    __slots__ = ("verb", "objects", "commas", "semis")

    def __init__(self, verb: Node):
        self.verb = verb
        self.objects: list[Node] = []
        self.commas: list[tuple[int, int]] = []
        self.semis: list[tuple[int, int]] = []

    @property
    def end(self) -> int:
        return self.objects[-1].end


class Stmt:
    __slots__ = ("kind", "start", "end", "subject", "pos", "dot", "prefixes", "base",
                 "name", "iri", "sparql_style", "index")

    def __init__(self, kind: str, start: int):
        self.kind, self.start, self.end = kind, start, start
        self.subject: Node | None = None
        self.pos: list[PO] = []
        self.dot: tuple[int, int] | None = None
        self.prefixes: dict[str, str] = {}
        self.base = ""
        self.name: str | None = None      # prefix label for kind == "prefix"
        self.iri: str | None = None       # namespace / base IRI for directives
        self.sparql_style = False
        self.index = -1

    def triples(self, ids: list[int] | None = None) -> list[tuple]:
        """(s, p, o | None, literal | None) tuples; anonymous nodes get ids '_:c<n>'."""
        ids = ids if ids is not None else [0]
        out: list[tuple] = []

        def fresh() -> str:
            ids[0] += 1
            return f"_:c{ids[0]}"

        def term(n: Node) -> tuple[str | None, tuple | None]:
            if n.kind == "lit":
                return None, n.lit
            if n.kind in ("iri", "blank"):
                return n.key, None
            if n.kind == "anon":
                b = fresh()
                emit(b, n.pos)
                return b, None
            if not n.items:  # empty list
                return RDF_NIL, None
            head = cur = fresh()
            for i, item in enumerate(n.items):
                o, lit = term(item)
                out.append((cur, RDF_FIRST, o, lit))
                if i + 1 < len(n.items):
                    nxt = fresh()
                    out.append((cur, RDF_REST, nxt, None))
                    cur = nxt
                else:
                    out.append((cur, RDF_REST, RDF_NIL, None))
            return head, None

        def emit(s: str, pos: list[PO]) -> None:
            for po in pos:
                for obj in po.objects:
                    o, lit = term(obj)
                    out.append((s, po.verb.key, o, lit))

        if self.kind == "triples":
            s, _ = term(self.subject)
            emit(s, self.pos)
        return out


class Document:
    def __init__(self, text: str, base: str = ""):
        self.text = text
        self.base0 = base
        self.toks = tokenize(text)
        self.comments = [(a, b) for k, a, b in self.toks if k == "comment"]
        self.statements: list[Stmt] = []
        self._parse()
        self.by_subject: dict[str, list[Stmt]] = {}
        for st in self.statements:
            if st.kind == "triples" and st.subject.kind == "iri":
                self.by_subject.setdefault(st.subject.key, []).append(st)

    # ---- helpers for the edit planner ----
    def has_comment(self, a: int, b: int) -> bool:
        return any(ca < b and cb > a for ca, cb in self.comments)

    def line_start(self, pos: int) -> int:
        return self.text.rfind("\n", 0, pos) + 1

    def column(self, pos: int) -> int:
        return pos - self.line_start(pos)

    # ---- parser ----
    def _parse(self) -> None:
        text, toks = self.text, self.toks
        sig = [i for i, t in enumerate(toks) if t[0] not in ("ws", "comment")]
        n = len(sig)
        prefixes: dict[str, str] = {}
        base = self.base0
        i = 0

        def tok(j: int) -> tuple[str, int, int]:
            if j >= n:
                raise TurtleSyntaxError("unexpected end of file", len(text))
            return toks[sig[j]]

        def is_punct(j: int, ch: str) -> bool:
            if j >= n:
                return False
            k, a, _ = toks[sig[j]]
            return k == "punct" and text[a] == ch

        def iri_of(j: int) -> str:
            k, a, b = tok(j)
            if k == "iri":
                return resolve_iri(text[a + 1:b - 1], base)
            if k == "pname":
                word = text[a:b]
                pfx, local = word.split(":", 1)
                if pfx not in prefixes:
                    raise TurtleSyntaxError(f"undeclared prefix {pfx}:", a)
                return prefixes[pfx] + (_LOCAL_ESC.sub(r"\1", local) if "\\" in local else local)
            raise TurtleSyntaxError(f"expected an IRI, found {text[a:b]!r}", a)

        def parse_po_list(j: int, closer: str) -> tuple[list[PO], int]:
            pos: list[PO] = []
            while True:
                k, a, b = tok(j)
                if k == "kw" and text[a:b] == "a":
                    verb = Node("iri", a, b, RDF_TYPE)
                elif k in ("iri", "pname"):
                    verb = Node("iri", a, b, iri_of(j))
                else:
                    raise TurtleSyntaxError(f"expected a predicate, found {text[a:b]!r}", a)
                j += 1
                po = PO(verb)
                while True:
                    obj, j = parse_node(j, True)
                    po.objects.append(obj)
                    if is_punct(j, ","):
                        po.commas.append(tok(j)[1:])
                        j += 1
                        continue
                    break
                pos.append(po)
                while is_punct(j, ";"):
                    po.semis.append(tok(j)[1:])
                    j += 1
                if is_punct(j, closer):
                    return pos, j
                if not po.semis:
                    k, a, b = tok(j)
                    raise TurtleSyntaxError(f"expected ';' or '{closer}', found {text[a:b]!r}", a)

        def parse_node(j: int, allow_literal: bool) -> tuple[Node, int]:
            k, a, b = tok(j)
            if k in ("iri", "pname"):
                return Node("iri", a, b, iri_of(j)), j + 1
            if k == "bnode":
                return Node("blank", a, b, text[a:b]), j + 1
            if k == "star":
                raise Unsupported("RDF-star (quoted triples) is not supported", a)
            if k == "punct" and text[a] == "[":
                node = Node("anon", a, a)
                j += 1
                if not is_punct(j, "]"):
                    node.pos, j = parse_po_list(j, "]")
                node.end = tok(j)[2]
                return node, j + 1
            if k == "punct" and text[a] == "(":
                node = Node("list", a, a)
                j += 1
                while not is_punct(j, ")"):
                    item, j = parse_node(j, True)
                    node.items.append(item)
                node.end = tok(j)[2]
                return node, j + 1
            if not allow_literal:
                raise TurtleSyntaxError(f"expected a subject, found {text[a:b]!r}", a)
            if k == "str":
                q = 3 if text.startswith(('"""', "'''"), a) else 1
                value = unescape_string(text[a + q:b - q])
                lang, dt, end = "", "", b
                if j + 1 < n:
                    k2, a2, b2 = toks[sig[j + 1]]
                    if k2 == "lang":
                        lang, end, j = text[a2 + 1:b2].lower(), b2, j + 1
                    elif k2 == "dtmark":
                        dt = iri_of(j + 2)
                        end, j = tok(j + 2)[2], j + 2
                        if dt == XSD_STRING:
                            dt = ""
                return Node("lit", a, end, lit=(value, lang, dt)), j + 1
            if k == "num":
                word = text[a:b]
                dt = XSD + ("double" if ("e" in word or "E" in word) else "decimal" if "." in word else "integer")
                return Node("lit", a, b, lit=(word, "", dt)), j + 1
            if k == "kw" and text[a:b] in ("true", "false"):
                return Node("lit", a, b, lit=(text[a:b], "", XSD + "boolean")), j + 1
            raise TurtleSyntaxError(f"unexpected {text[a:b]!r}", a)

        while i < n:
            k, a, b = tok(i)
            word = text[a:b]
            at_form = k == "lang" and word in ("@prefix", "@base")
            sparql_form = k == "kw" and word.upper() in ("PREFIX", "BASE")
            st = Stmt("triples", a)
            st.index = len(self.statements)
            if at_form or sparql_form:
                what = word.lstrip("@").lower()
                st.kind, st.sparql_style = what, sparql_form
                i += 1
                if what == "prefix":
                    k2, a2, b2 = tok(i)
                    if k2 != "pname" or not text[a2:b2].endswith(":"):
                        raise TurtleSyntaxError("expected a prefix name such as ex:", a2)
                    st.name = text[a2:b2 - 1]
                    i += 1
                k3, a3, b3 = tok(i)
                if k3 != "iri":
                    raise TurtleSyntaxError("expected <IRI> in directive", a3)
                st.iri = resolve_iri(text[a3 + 1:b3 - 1], base)
                st.end = b3
                i += 1
                if at_form:
                    if not is_punct(i, "."):
                        raise TurtleSyntaxError("expected '.' after directive", st.end)
                    st.dot = tok(i)[1:]
                    st.end = st.dot[1]
                    i += 1
                if what == "prefix":
                    prefixes = {**prefixes, st.name: st.iri}
                else:
                    base = st.iri
                st.prefixes, st.base = prefixes, base
            else:
                st.prefixes, st.base = prefixes, base
                st.subject, i = parse_node(i, False)
                if not (st.subject.kind == "anon" and is_punct(i, ".")):
                    st.pos, i = parse_po_list(i, ".")
                if not is_punct(i, "."):
                    raise TurtleSyntaxError("expected '.' at end of statement", st.subject.end)
                st.dot = tok(i)[1:]
                st.end = st.dot[1]
                i += 1
            self.statements.append(st)
        self.prefixes, self.base = prefixes, base
