"""SHACL validation of the loaded instance data.

The shapes are those of the open files, as for the Quality tab. The data is what the graph engine holds. A Fuseki
server that offers its SHACL service does the validation itself; any other engine hands the loaded data to the
validator the app already uses for files. Either way the answer has the same form."""

from __future__ import annotations

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF

from ontodesk.core.model import Model
from ontodesk.data import engine as engines
from ontodesk.data import mappings

SH = "http://www.w3.org/ns/shacl#"
SHOWN = 300
_SEVERITY = {"Violation": "error", "Warning": "warning", "Info": "info"}


def _loaded(engine) -> tuple[set[str], Graph]:
    """The addresses of the loaded instances, and everything loaded about them as a graph."""
    res = engine.select(f'SELECT ?s ?p ?o WHERE {{ GRAPH ?g {{ ?s ?p ?o }} FILTER(STRSTARTS(STR(?g), "{mappings.DATA_GRAPH}")) }}')
    g, subjects = Graph(), set()
    for s_, p_, o in res["rows"]:
        if s_["type"] != "uri":
            continue
        subjects.add(s_["value"])
        obj = (URIRef(o["value"]) if o["type"] == "uri" else BNode(o["value"]) if o["type"] == "bnode"
               else Literal(o["value"], lang=o.get("lang") or None, datatype=URIRef(o["datatype"]) if o.get("datatype") and not o.get("lang") else None))
        g.add((URIRef(s_["value"]), URIRef(p_["value"]), obj))
    return subjects, g


def _items(report: Graph, m: Model, subjects: set[str]) -> list[dict]:
    out = []
    for res in report.subjects(RDF.type, URIRef(SH + "ValidationResult")):
        focus = report.value(res, URIRef(SH + "focusNode"))
        if not isinstance(focus, URIRef) or str(focus) not in subjects:
            continue                                 # about a term of the files: the Quality tab reports those already
        path, msg, sev = (report.value(res, URIRef(SH + x)) for x in ("resultPath", "resultMessage", "resultSeverity"))
        text = (f"{m.display(str(path))}: " if isinstance(path, URIRef) else "") + (str(msg) if msg else "fails a shape constraint")
        out.append({"iri": str(focus), "message": text, "severity": _SEVERITY.get(str(sev).rsplit("#", 1)[-1], "error") if sev is not None else "error"})
    return sorted(out, key=lambda i: ({"error": 0, "warning": 1, "info": 2}[i["severity"]], i["iri"], i["message"]))


def validate(m: Model, engine=None, limit: int | None = SHOWN) -> dict:
    """Check the loaded instances against the shapes of the open files. `limit`: how many findings to hand back."""
    shapes = m.quality()["shapes"]
    if not shapes:
        return {"shapes": 0, "instances": 0, "count": 0, "items": [], "by": None}
    engine = engine or engines.current()
    subjects, data = _loaded(engine)
    if not subjects:
        return {"shapes": shapes, "instances": 0, "count": 0, "items": [], "by": None}
    report, by = None, "the app"
    if hasattr(engine, "shacl"):
        mappings.sync_model(engine)                  # the engine validates against the model as it is now
        answer = engine.shacl(m.graph.serialize(format="turtle").encode("utf-8"))
        if answer is not None:
            report, by = Graph().parse(data=answer, format="turtle"), "Fuseki"
    if report is None:                               # no SHACL service there: the app's own validator, on the loaded data and the model
        from pyshacl import validate as run

        _, report, _ = run(data + m.graph, shacl_graph=m.graph, inference="none", abort_on_first=False, allow_warnings=True)
    items = _items(report, m, subjects)
    return {"shapes": shapes, "instances": len(subjects), "count": len(items), "items": items[:limit] if limit else items, "by": by}
