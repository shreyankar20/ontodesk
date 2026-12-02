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
    return get_model(parse_file_ids(files)).quality()
