"""Endpoints for the reasoner."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from ontodesk.core import reasoner
from ontodesk.core.store import get_model, parse_file_ids

router = APIRouter()


class ReasonRequest(BaseModel):
    files: list[str]
    reasoner: str = "elk"


@router.get("/api/reason")
def reason_available() -> dict:
    return {"available": reasoner.find() is not None, "reasoners": reasoner.REASONERS}


@router.post("/api/reason")
def reason(req: ReasonRequest) -> dict:
    """Run the reasoner on the open files, unsaved edits included. Nothing is written."""
    return reasoner.run(get_model(parse_file_ids(",".join(req.files))), req.reasoner)


class WhyRequest(BaseModel):
    files: list[str]
    reasoner: str = "elk"
    kind: str
    a: str
    b: str


@router.post("/api/reason/why")
def reason_why(req: WhyRequest) -> dict:
    """The written statements an inferred statement follows from."""
    return reasoner.why(get_model(parse_file_ids(",".join(req.files))), req.reasoner, req.kind, req.a, req.b)
