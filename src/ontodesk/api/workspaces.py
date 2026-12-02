"""Endpoints for workspaces: list, create, switch, rename, delete."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from ontodesk.core.store import write_guard
from ontodesk.versions import spaces

router = APIRouter()


class NameRequest(BaseModel):
    name: str


class SwitchRequest(BaseModel):
    id: str


@router.get("/api/workspaces")
def list_workspaces() -> dict:
    return spaces.listing()


@router.post("/api/workspaces", status_code=201)
def create_workspace(req: NameRequest, request: Request) -> dict:
    """Create an empty workspace and make it the active one."""
    write_guard(request)
    return spaces.create(req.name)


@router.post("/api/workspaces/switch")
def switch_workspace(req: SwitchRequest, request: Request) -> dict:
    write_guard(request)
    return spaces.switch(req.id)


@router.post("/api/workspaces/{wid}/rename")
def rename_workspace(wid: str, req: NameRequest, request: Request) -> dict:
    write_guard(request)
    return spaces.rename(wid, req.name)


@router.delete("/api/workspaces/{wid}")
def delete_workspace(wid: str, request: Request) -> dict:
    write_guard(request)
    return spaces.delete(wid)
