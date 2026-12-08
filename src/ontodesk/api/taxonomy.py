"""The taxonomy over the web: the trees, moving terms, and the proposals."""
from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from ontodesk.core import taxonomy
from ontodesk.core.store import write_guard

router = APIRouter()


class MoveBody(BaseModel):
    iris: list[str]
    broader: str | None = None


class PairsBody(BaseModel):
    pairs: list[dict]


@router.get("/api/taxonomy")
def taxonomy_tree() -> dict:
    return taxonomy.tree()


@router.get("/api/taxonomy/proposals")
def taxonomy_proposals() -> dict:
    return taxonomy.proposals()


@router.post("/api/taxonomy/move")
def taxonomy_move(body: MoveBody, request: Request) -> dict:
    write_guard(request)
    return taxonomy.move(body.iris, body.broader)


@router.post("/api/taxonomy/accept")
def taxonomy_accept(body: PairsBody, request: Request) -> dict:
    write_guard(request)
    return taxonomy.accept(body.pairs)


@router.post("/api/taxonomy/dismiss")
def taxonomy_dismiss(body: PairsBody, request: Request) -> dict:
    write_guard(request)
    return taxonomy.dismiss(body.pairs)
