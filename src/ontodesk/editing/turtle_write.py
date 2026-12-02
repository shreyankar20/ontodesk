"""Writes individual Turtle terms for insertion into an existing file, in that file's own style."""

from __future__ import annotations

import re

from ontodesk.editing.turtle_cst import RDF_TYPE, XSD, XSD_STRING

_LOCAL_SAFE = re.compile(r"^[A-Za-z0-9_](?:[A-Za-z0-9_\-.]*[A-Za-z0-9_\-])?$")
_IRI_BAD = re.compile(r'[\x00-\x20<>"{}|^`\\]')
_INT = re.compile(r"^[+-]?\d+$")
_DEC = re.compile(r"^[+-]?\d*\.\d+$")
_DBL = re.compile(r"^[+-]?(?:\d+\.\d*[eE][+-]?\d+|\.\d+[eE][+-]?\d+|\d+[eE][+-]?\d+)$")
_LANG = re.compile(r"^[A-Za-z]+(?:-[A-Za-z0-9]+)*$")

WELL_KNOWN = {
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "owl": "http://www.w3.org/2002/07/owl#",
    "xsd": XSD,
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "dct": "http://purl.org/dc/terms/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcat": "http://www.w3.org/ns/dcat#",
    "prov": "http://www.w3.org/ns/prov#",
    "foaf": "http://xmlns.com/foaf/0.1/",
    "sh": "http://www.w3.org/ns/shacl#",
}


class WriteError(ValueError):
    pass


def split_pname(iri: str, prefixes: dict[str, str]) -> tuple[str, str] | None:
    """(prefix, local) for the longest declared namespace that yields a safely writable local name."""
    best = None
    for pfx, ns in prefixes.items():
        if ns and iri.startswith(ns) and len(iri) > len(ns) and _LOCAL_SAFE.match(iri[len(ns):]):
            if best is None or len(ns) > len(prefixes[best]) or (len(ns) == len(prefixes[best]) and len(pfx) < len(best)):
                best = pfx
    return (best, iri[len(prefixes[best]):]) if best is not None else None


def write_iri(iri: str, prefixes: dict[str, str], doc_base: str = "") -> str:
    if not iri or _IRI_BAD.search(iri):
        raise WriteError(f"not a valid IRI: {iri!r}")
    pn = split_pname(iri, prefixes)
    if pn:
        return f"{pn[0]}:{pn[1]}"
    # never spell out an address that only exists because of where the file happens to live
    if doc_base:
        doc = doc_base.split("#", 1)[0]
        if iri == doc:
            return "<>"
        if iri.startswith(doc + "#"):
            return f"<{iri[len(doc):]}>"
    return f"<{iri}>"


def write_verb(iri: str, prefixes: dict[str, str], doc_base: str = "", use_a: bool = True) -> str:
    return "a" if iri == RDF_TYPE and use_a else write_iri(iri, prefixes, doc_base)


def _quote(value: str) -> str:
    out = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20 or ch == "\x7f":
            out.append(f"\\u{ord(ch):04X}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _quote_long(value: str) -> str:
    # multi-line text keeps its real line breaks, as people write definitions by hand
    body = value.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "\\r")
    return '"""' + body + '"""'


def write_literal(lit: tuple, prefixes: dict[str, str], doc_base: str = "") -> str:
    value, lang, dt = lit
    if lang:
        if not _LANG.match(lang):
            raise WriteError(f"not a valid language tag: {lang!r}")
        return (_quote_long(value) if "\n" in value else _quote(value)) + "@" + lang
    if dt and dt != XSD_STRING:
        short = (dt == XSD + "integer" and _INT.match(value)) or (dt == XSD + "decimal" and _DEC.match(value)) \
            or (dt == XSD + "double" and _DBL.match(value)) or (dt == XSD + "boolean" and value in ("true", "false"))
        if short:
            return value
        return _quote(value) + "^^" + write_iri(dt, prefixes, doc_base)
    return _quote_long(value) if "\n" in value else _quote(value)
