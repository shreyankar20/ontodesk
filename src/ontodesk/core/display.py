"""How terms and statements are written out for people: short names instead of full IRIs."""

from __future__ import annotations

from ontodesk.core.vocabulary import NS
from ontodesk.editing import turtle_write


def display_term(iri: str, prefixes: dict) -> str:
    pn = turtle_write.split_pname(iri, prefixes)
    return f"{pn[0]}:{pn[1]}" if pn else f"<{iri}>"


def show_statement(key: tuple, prefixes: dict) -> dict:
    direction, p_, kind, value = key
    prefixes = {**NS, **prefixes}          # rdf:type etc. read as such even when the file does not declare the prefix
    d = {"dir": direction, "p": p_, "pDisplay": display_term(p_, prefixes)}
    if kind == "lit":
        d["value"] = {"v": value[0], "lang": value[1], "dt": display_term(value[2], prefixes) if value[2] else ""}
    elif kind == "blank":
        d["value"] = {"blank": True}
    else:
        d["value"] = {"iri": value, "display": display_term(value, prefixes)}
    return d
