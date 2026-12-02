"""Scan Turtle source text for statement boundaries, subjects and line ranges, without building a graph."""

from __future__ import annotations

import bisect
import re
from urllib.parse import urljoin


_TOKEN = re.compile(
    r'"""(?:[^"\\]|\\[\s\S]|"(?!""))*"""|\'\'\'(?:[^\'\\]|\\[\s\S]|\'(?!\'\'))*\'\'\''
    r'|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\''
    r"|<[^<>\n]*>|(?<!\\)#[^\n]*|[\[\]()]|\.(?=[\s#]|\Z)"
    r"|^[ \t]*(?:PREFIX|BASE)\b[^<.]*<[^<>\n]*>",
    re.M | re.I,
)
_SKIP = re.compile(r"(?:\s+|#[^\n]*)*")
_PREFIX_DECL = re.compile(r"^@?prefix\s+([^\s:]*):\s*<([^>]*)>", re.I)
_BASE_DECL = re.compile(r"^@?base\s+<([^>]*)>", re.I)
_PNAME = re.compile(r"""^([^\W\d_][\w.\-]*)?:((?:\\.|[^\s;,()\[\]"'<>])*)""")
_ABS_IRI = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
_UCHAR = re.compile(r"\\u([0-9A-Fa-f]{4})|\\U([0-9A-Fa-f]{8})")


def _unescape_iri(iri: str) -> str:
    """Turtle allows \\uXXXX / \\UXXXXXXXX escapes inside <…>; rdflib decodes them, so must we."""
    return _UCHAR.sub(lambda mm: chr(int(mm.group(1) or mm.group(2), 16)), iri) if "\\" in iri else iri


def _resolve(rel: str, base: str) -> str:
    rel = _unescape_iri(rel)
    if _ABS_IRI.match(rel) or not base:
        return rel
    # urljoin drops an empty fragment ("<#>" -> base without "#"); rdflib keeps it, so match rdflib
    if rel.startswith("#"):
        return base.split("#", 1)[0] + rel
    if rel == "":
        return base
    return urljoin(base, rel)


def _subject_of(stmt: str, ctx: dict) -> str | None:
    m = _PREFIX_DECL.match(stmt)
    if m:
        ctx["prefixes"][m.group(1)] = _resolve(m.group(2), ctx["base"])
        return None
    m = _BASE_DECL.match(stmt)
    if m:
        ctx["base"] = _resolve(m.group(1), ctx["base"])
        if ctx["base"] not in ctx["bases"]:
            ctx["bases"].append(ctx["base"])
        return None
    if stmt.startswith("<"):
        end = stmt.find(">")
        return _resolve(stmt[1:end], ctx["base"]) if end > 0 else None
    if stmt.startswith(("_:", "[", "(")):
        return None
    m = _PNAME.match(stmt)
    if m:
        local = re.sub(r"\\(.)", r"\1", m.group(2).rstrip("."))
        ns = ctx["prefixes"].get(m.group(1) or "")
        return ns + local if ns is not None else None
    return None


def scan_source(text: str, base: str) -> dict:
    n = len(text)
    stmts: list[tuple[int, int]] = []
    depth = 0
    start = _SKIP.match(text, 0).end()
    for m in _TOKEN.finditer(text):
        if m.start() < start:
            continue
        tok = m.group(0)
        c = tok[0]
        if c in "[(":
            depth += 1
        elif c in "])":
            depth -= 1
        elif tok == "." and depth <= 0:
            stmts.append((start, m.end()))
            depth = 0
            start = _SKIP.match(text, m.end()).end()
        elif tok.lstrip()[:4].upper() in ("PREF", "BASE") and text[start:start + 6].upper().startswith(("PREFIX", "BASE")):
            stmts.append((start, m.end()))
            depth = 0
            start = _SKIP.match(text, m.end()).end()
    if start < n and text[start:].strip():
        stmts.append((start, n))

    ctx = {"prefixes": {}, "base": base, "bases": [base]}
    subjects = [_subject_of(text[s:min(e, s + 4000)], ctx) for s, e in stmts]

    line_starts = [0] + [m.end() for m in re.finditer("\n", text)]
    line_count = len(line_starts)

    def line_of(pos: int) -> int:
        return bisect.bisect_right(line_starts, pos) - 1

    chunks: list[dict] = []
    cursor = 0
    for (s, e), subj in zip(stmts, subjects):
        s_line, e_line = line_of(s), line_of(max(s, e - 1))
        last = chunks[-1] if chunks else None
        if last and last["type"] == "stmt" and s_line <= last["eL"]:
            last["eL"] = max(last["eL"], e_line)
            if subj:
                last["subjects"].append(subj)
            cursor = last["eL"] + 1
            continue
        if s_line > cursor:
            chunks.append({"type": "gap", "sL": cursor, "eL": s_line - 1})
        chunks.append({"type": "stmt", "sL": s_line, "eL": e_line, "subjects": [subj] if subj else []})
        cursor = e_line + 1
    if cursor < line_count:
        chunks.append({"type": "gap", "sL": cursor, "eL": line_count - 1})

    defined: dict[str, list[int]] = {}
    for idx, ch in enumerate(chunks):
        for subj in ch.get("subjects", []):
            defined.setdefault(subj, []).append(idx)

    return {"prefixes": ctx["prefixes"], "bases": ctx["bases"], "chunks": chunks, "defined": defined, "line_count": line_count}
