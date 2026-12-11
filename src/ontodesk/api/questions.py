"""Endpoints for the Competency page: every ontology file of the workspace has its own questions and check."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from ontodesk.core import questions, store
from ontodesk.core.store import ApiError, write_guard

router = APIRouter()


class SaveBody(BaseModel):
    file: str
    questions: list[str] | str | None = None


class CheckBody(BaseModel):
    file: str


@router.get("/api/questions")
def questions_state() -> dict:
    """Per ontology file its questions and last check, and the files there are."""
    return questions.state()


@router.put("/api/questions")
def questions_save(body: SaveBody, request: Request) -> dict:
    write_guard(request)
    return questions.save(body.file, body.questions)


@router.post("/api/questions/check")
def questions_check(body: CheckBody, request: Request) -> dict:
    """Ask the model, part by part, whether the file can answer its questions."""
    write_guard(request)
    return questions.check(body.file)


@router.post("/api/questions/unfiled")
def questions_unfiled(body: CheckBody, request: Request) -> dict:
    """Give the questions that wait for a file (kept from a draft that wrote none) to this file."""
    write_guard(request)
    return questions.take_unfiled(body.file)


class GapsBody(BaseModel):
    file: str
    parts: list[str] | None = None          # only these open parts; none: all that are open


class AddBody(BaseModel):
    file: str
    classes: list[dict] = []
    relations: list[dict] = []
    attributes: list[dict] = []


@router.post("/api/questions/gaps")
def questions_gaps(body: GapsBody, request: Request) -> dict:
    """What the model proposes to add to the file so that open parts can be answered. Nothing is written."""
    write_guard(request)
    return questions.gaps(body.file, body.parts)


@router.post("/api/questions/gaps/add", status_code=201)
def questions_gaps_add(body: AddBody, request: Request) -> dict:
    """Write the proposals the person kept into the ontology file."""
    write_guard(request)
    return questions.add(body.file, body.classes, body.relations, body.attributes)


class FileBody(BaseModel):
    kind: str = "xlsx"
    what: str = "questions"          # "sample": a sheet to fill in | "questions": the questions with the last check
    folder: str = ""
    replace: bool = False
    files: list[str] | None = None          # the ontology files whose questions go out, one sheet each; none: every file with questions
    coverage: list[dict] | None = None      # a result from elsewhere (the questions of a draft); else the last check of this page


@router.post("/api/questions/export")
def questions_export(body: FileBody) -> Response:
    """A sample sheet to fill in, or the questions with their last result, as a workbook or CSV."""
    name, content, media = questions.build(body.kind, body.what, body.coverage, body.files)
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/api/questions/export/save")
def questions_export_save(body: FileBody, request: Request) -> dict:
    """Write that file into a folder on this computer."""
    write_guard(request)
    if not store.LOCAL_FILES:
        raise ApiError(403, "no_local_files", "This app was not started with access to files on this machine.")
    return questions.save_to(body.folder, body.kind, body.what, body.replace, body.coverage, body.files)
