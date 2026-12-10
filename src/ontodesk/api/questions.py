"""Endpoints for the Questions page: competency questions put to the ontology files of the workspace."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from ontodesk.core import questions, store
from ontodesk.core.store import ApiError, write_guard

router = APIRouter()


class SaveBody(BaseModel):
    questions: list[str] | str | None = None
    files: list[str] | None = None


class CheckBody(BaseModel):
    files: list[str] | None = None


@router.get("/api/questions")
def questions_state() -> dict:
    """The questions, the files chosen, the files there are, and the last check."""
    return questions.state()


@router.put("/api/questions")
def questions_save(body: SaveBody, request: Request) -> dict:
    write_guard(request)
    return questions.save(body.questions, body.files)


@router.post("/api/questions/check")
def questions_check(body: CheckBody, request: Request) -> dict:
    """Ask the model, part by part, whether the chosen files can answer the questions."""
    write_guard(request)
    return questions.check(body.files)


class FileBody(BaseModel):
    kind: str = "xlsx"
    what: str = "questions"          # "sample": a sheet to fill in | "questions": the questions with the last check
    folder: str = ""
    replace: bool = False
    coverage: list[dict] | None = None      # a result from elsewhere (the questions of a draft); else the last check of this page


@router.post("/api/questions/export")
def questions_export(body: FileBody) -> Response:
    """A sample sheet to fill in, or the questions with their last result, as a workbook or CSV."""
    name, content, media = questions.build(body.kind, body.what, body.coverage)
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/api/questions/export/save")
def questions_export_save(body: FileBody, request: Request) -> dict:
    """Write that file into a folder on this computer."""
    write_guard(request)
    if not store.LOCAL_FILES:
        raise ApiError(403, "no_local_files", "This app was not started with access to files on this machine.")
    return questions.save_to(body.folder, body.kind, body.what, body.replace, body.coverage)
