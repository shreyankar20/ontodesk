"""Mappings as R2RML, the W3C standard for saying how database tables become RDF.

Export writes every mapping as R2RML (a Turtle file), so the same mapping can be run by another tool. Import
reads an R2RML file and makes mappings of it. What a mapping of this app can say is a part of R2RML: one class
per table, an address made from one key column, and columns that become values or links. An R2RML file that
uses more than that (joins between tables, constants, addresses made of several columns) is imported as far as
it fits, and what was left out is reported."""

from __future__ import annotations

import re

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS

from ontodesk.core.store import ApiError
from ontodesk.data import config, mappings

RR = Namespace("http://www.w3.org/ns/r2rml#")
MAP = "urn:ontodesk:mapping:"
_COLUMN_IN_TEMPLATE = re.compile(r"\{((?:[^{}\\]|\\.)+)\}")


# ---------------------------------------------------------------- export

def _ident(name: str) -> str:
    """A table or column name as SQL writes it when it must be taken exactly as it is."""
    return '"' + name.replace('"', '""') + '"'


def _table(name: str) -> str:
    return ".".join(_ident(part) for part in name.split(".", 1))


def _lit(text: str) -> str:
    if "\n" in text or "\r" in text:
        return '"""' + text.replace("\\", "\\\\").replace('"""', '\\"\\"\\"') + '"""'
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _template(template: str, column: str) -> str:
    return template.replace("{key}", "{" + _ident(column) + "}")


def export(ids: list[str] | None = None) -> str:
    """The mappings of the workspace (or the given ones) as one R2RML document."""
    names = {k: v.get("name") or k for k, v in config.sources().items()}
    lines = ["# R2RML mappings, written by OntoDesk. One triples map per table.",
             "@prefix rr: <http://www.w3.org/ns/r2rml#> .", "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
             "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .", ""]
    for mid, m in sorted(mappings.all_mappings().items(), key=lambda kv: kv[1].get("name", "").lower()):
        if ids and mid not in ids:
            continue
        for n, inp in enumerate(mappings._expanded(m), 1):       # a table with several key columns: one triples map per key column
            table = f"rr:sqlQuery {_lit(inp['query'])}" if inp.get("query") else f"rr:tableName {_lit(_table(inp['table']))}"
            parts = [f"<{MAP}{mid}:{n}> a rr:TriplesMap", f"    rdfs:label {_lit(m['name'])}",
                     f"    rdfs:comment {_lit('Source: ' + names.get(m.get('source'), 'unknown'))}",
                     f"    rr:logicalTable [ {table} ]",
                     f"    rr:subjectMap [ rr:template {_lit(_template(m['template'], inp['key']))} ; rr:class <{m['class']}> ]"]
            if inp.get("label"):
                parts.append(f"    rr:predicateObjectMap [ rr:predicate rdfs:label ; rr:objectMap [ rr:column {_lit(_ident(inp['label']))} ] ]")
            for c in inp.get("columns") or []:
                if c.get("kind") == "link":
                    obj = f"rr:template {_lit(_template(c['template'], c['column']))} ; rr:termType rr:IRI"
                else:
                    obj = f"rr:column {_lit(_ident(c['column']))}"
                    if c.get("lang"):
                        obj += f" ; rr:language {_lit(c['lang'])}"
                    elif c.get("datatype"):
                        obj += f" ; rr:datatype <{c['datatype']}>"
                parts.append(f"    rr:predicateObjectMap [ rr:predicate <{c['property']}> ; rr:objectMap [ {obj} ] ]")
            lines += [" ;\n".join(parts) + " .", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- import

def _plain(name: str) -> str:
    """An SQL name without its quotes: "A"."B" becomes A.B."""
    parts = re.findall(r'"((?:[^"]|"")*)"|`([^`]*)`|\[([^\]]*)\]|([^.\s"`\[\]]+)', name.strip())
    return ".".join((a.replace('""', '"') or b or c or d) for a, b, c, d in parts)


def _one_column(template: str) -> tuple[str, str] | None:
    """(address with {key}, column) of a template that uses exactly one column."""
    found = _COLUMN_IN_TEMPLATE.findall(template)
    if len(found) != 1:
        return None
    return _COLUMN_IN_TEMPLATE.sub("{key}", template), _plain(found[0].replace("\\", ""))


def read(text: str) -> tuple[list[dict], list[str]]:
    """The mappings an R2RML document describes, and what in it could not be taken over."""
    g = Graph()
    try:
        g.parse(data=text, format="turtle")
    except Exception as err:
        raise ApiError(422, "bad_file", f"That is not a Turtle file that can be read: {str(err).splitlines()[0][:200]}") from err
    maps = set(g.subjects(RR.logicalTable, None)) | set(g.subjects(RDF.type, RR.TriplesMap))
    if not maps:
        raise ApiError(422, "bad_file", "The file has no R2RML mappings in it (no rr:TriplesMap).")
    notes, found = [], {}
    for tm in sorted(maps, key=str):
        name = str(g.value(tm, RDFS.label) or "") or (str(tm).rsplit("#", 1)[-1].rsplit("/", 1)[-1] if isinstance(tm, URIRef) else "mapping")
        said = lambda why, name=name: notes.append(f"{name}: {why}")       # noqa: E731
        lt = g.value(tm, RR.logicalTable)
        table, query = (g.value(lt, RR.tableName), g.value(lt, RR.sqlQuery)) if lt is not None else (None, None)
        if table is None and query is None:
            said("left out, it names no table and no query")
            continue
        sm = g.value(tm, RR.subjectMap)
        template = g.value(sm, RR.template) if sm is not None else None
        classes = list(g.objects(sm, RR["class"])) if sm is not None else []
        key = _one_column(str(template)) if template is not None else None
        if key is None or not classes:
            said("left out, its subjects are not made from one column with a class" if classes else "left out, its subjects have no class")
            continue
        if len(classes) > 1:
            said(f"only the first of its {len(classes)} classes is used")
        inp = {"table": "" if query is not None else _plain(str(table)), "query": str(query).strip() if query is not None else "", "key": key[1], "label": "", "columns": []}
        for pom in g.objects(tm, RR.predicateObjectMap):
            pred = g.value(pom, RR.predicate) or g.value(g.value(pom, RR.predicateMap) or BNode(), RR.constant)
            om = g.value(pom, RR.objectMap)
            if not isinstance(pred, URIRef) or om is None:
                said("a column was left out, its property or its value is written in a way this app does not map" + (" (a constant)" if g.value(pom, RR.object) is not None else ""))
                continue
            column, otemplate = g.value(om, RR.column), g.value(om, RR.template)
            if g.value(om, RR.parentTriplesMap) is not None:
                said(f"{pred} was left out, it joins another table")
            elif column is not None:
                if pred == RDFS.label and not inp["label"]:
                    inp["label"] = _plain(str(column))
                else:
                    lang, dt = g.value(om, RR.language), g.value(om, RR.datatype)
                    inp["columns"].append({"column": _plain(str(column)), "property": str(pred), "kind": "value", "lang": str(lang) if lang else "", "datatype": str(dt) if dt else ""})
            elif otemplate is not None and _one_column(str(otemplate)) and g.value(om, RR.termType) != RR.Literal:
                address, col = _one_column(str(otemplate))
                inp["columns"].append({"column": col, "property": str(pred), "kind": "link", "template": address})
            else:
                said(f"{pred} was left out, its value is not one column")
        # tables that fill the same class at the same address are one mapping with several tables
        group = found.setdefault((str(classes[0]), key[0]), {"name": name if isinstance(g.value(tm, RDFS.label), Literal) else "", "class": str(classes[0]), "template": key[0], "inputs": []})
        group["inputs"].append(inp)
    return list(found.values()), notes


def bring_in(text: str, source: str) -> dict:
    """Make mappings from an R2RML document, all reading the given data source."""
    config.source(source)                            # it must exist
    made, notes = read(text)
    created = []
    for m in made:
        try:
            created.append(mappings.put(None, {**m, "source": source})["name"])
        except ApiError as err:
            notes.append(f"{m.get('name') or m['class']}: left out, {err.detail}")
    return {"created": created, "notes": notes}
