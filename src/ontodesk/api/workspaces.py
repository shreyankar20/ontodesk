"""Endpoints for workspaces: list, create, switch, rename, delete."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from pathlib import Path

from ontodesk.core import store
from ontodesk.core.store import ApiError, write_guard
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


class FolderRequest(BaseModel):
    path: str


@router.post("/api/workspaces/folder", status_code=201)
def open_folder(req: FolderRequest, request: Request) -> dict:
    """A folder that is already on this computer (a Git checkout, for one) as a workspace. It stays where it is."""
    write_guard(request)
    if not store.LOCAL_FILES:
        raise ApiError(400, "bad_request", "This app cannot reach the folders of this computer.")
    folder = Path(req.path.strip()).expanduser()
    if not req.path.strip() or not folder.is_dir():
        raise ApiError(404, "no_folder", "That folder does not exist.")
    folder = folder.resolve()
    for w in spaces.listing()["workspaces"]:             # already a workspace: go to it instead of listing it twice
        if w.get("folder") and Path(w["folder"]).resolve() == folder:
            return spaces.switch(w["id"])
    return spaces.add_folder(folder.name, folder)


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
