"""Endpoints for viewing: the graph, a single node, SPARQL and the quality report."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ontodesk.core.sparql import run_sparql, SPARQL_MAX_ROWS
from ontodesk.core.store import get_model, parse_file_ids

router = APIRouter()


class SparqlWarmRequest(BaseModel):
    files: list[str] = Field(..., min_length=1)


class SparqlRequest(BaseModel):
    files: list[str] = Field(..., min_length=1)
    query: str = Field(..., min_length=1, max_length=100_000)
    limit: int = Field(1000, ge=1, le=SPARQL_MAX_ROWS)




@router.get("/api/graph")
def graph(request: Request, files: str = Query(..., description="Comma-separated file ids to view together")) -> Response:
    model = get_model(parse_file_ids(files))
    if "gzip" in request.headers.get("accept-encoding", ""):
        # already compressed: the GZip middleware leaves responses with Content-Encoding alone
        return Response(model.graph_gzip(), media_type="application/json",
                        headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
    return Response(model.graph_bytes(), media_type="application/json")


@router.get("/api/node")
def node(files: str = Query(...), iri: str = Query(..., description="Node IRI, or _:id for a blank node")) -> dict:
    model = get_model(parse_file_ids(files))
    try:
        return model.node_json(iri)
    except KeyError as err:
        raise HTTPException(404, f"No node {iri} in the selected files.") from err


@router.post("/api/sparql/warm")
def sparql_warm(req: SparqlWarmRequest, background: BackgroundTasks) -> dict:
    """Start building the query graph in the background (called when the SPARQL tab opens), so the
    first query doesn't pay for it. Returns at once."""
    model = get_model(parse_file_ids(",".join(req.files)))
    if model._graph is None:
        background.add_task(lambda: model.graph)
    return {"ready": model._graph is not None}


@router.post("/api/sparql")
def sparql(req: SparqlRequest) -> dict:
    model = get_model(parse_file_ids(",".join(req.files)))
    return run_sparql(model, req.query, req.limit)


@router.get("/api/quality")
def quality(files: str = Query(..., description="Comma-separated file ids")) -> dict:
    q = get_model(parse_file_ids(files)).quality()
    return {**q, "checks": [{k: v for k, v in c.items() if not k.startswith("_")} for c in q["checks"]]}


@router.get("/api/quality/download")
def quality_download(files: str = Query(..., description="Comma-separated file ids")) -> Response:
    """All issues of the quality report in one CSV file."""
    from ontodesk.core.quality import quality_csv
    model = get_model(parse_file_ids(files))
    stem = model.files[0]["name"].rsplit(".", 1)[0] if len(model.files) == 1 else "ontologies"
    more = []
    try:                                             # the loaded instances that break a shape belong in the same file
        from urllib.parse import unquote

        from ontodesk.core import store
        from ontodesk.data import mappings, shacl
        if store.WORKSPACE.root is not None and mappings.all_mappings():
            more = [[i["severity"], "SHACL on loaded data", unquote(i["iri"].rsplit("/", 1)[-1]), i["iri"], i["message"], "", "loaded data"]
                    for i in shacl.validate(model, limit=None)["items"]]
    except Exception:                                # noqa: S110  (an engine that is not reachable must not keep the file findings from downloading)
        pass
    # with a byte order mark, so that Excel reads the accents and arrows right
    return Response("\ufeff" + quality_csv(model, more), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{stem}-quality.csv"'})
