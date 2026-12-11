"""Endpoints for drafting a base ontology from documents, and for going through a vocabulary that is there already."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, UploadFile
from pydantic import BaseModel

from ontodesk.api.readings import gather
from ontodesk.core import draft
from ontodesk.core.store import ApiError, write_guard

router = APIRouter()


class WriteBody(BaseModel):
    file: str = "base-ontology.ttl"
    namespace: str = ""
    title: str = ""
    field: str = ""
    kinds: list[dict]
    concepts: list[dict]
    relations: list[dict] = []
    attributes: list[dict] = []
    questions: list[str] = []
    vocabulary: bool = True
    vocabularyFile: str = ""         # the vocabulary file the terms go to: one that is there, or the name of a new one; none: the one being worked on


class FieldBody(BaseModel):
    field: str


@router.get("/api/draft")
def draft_state() -> dict:
    """Where the draft stands: the files, the step, how far it is, and whether something is ready to look at."""
    return draft.state()


@router.post("/api/draft", status_code=202)
async def draft_start(request: Request, files: list[UploadFile] = File(...), field: str = Form(""), questions: str = Form("")) -> dict:
    """Begin a draft from files (a zip is taken as the files in it), a sentence or two about the field, and, if there
    are any, the questions the ontology should be able to answer, one per line."""
    write_guard(request)
    got, left = await gather(files)
    return draft.start(got, field, left, questions)


@router.post("/api/draft/questions")
async def draft_questions(request: Request, file: UploadFile = File(...)) -> dict:
    """The competency questions in an Excel, CSV or text file: one per row."""
    write_guard(request)
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise ApiError(413, "too_large", "That file is larger than 5 MB.")
    return {"questions": draft.questions_from_file(file.filename or "questions.txt", data)}


@router.post("/api/draft/stop")
def draft_stop(request: Request) -> dict:
    write_guard(request)
    return draft.stop()


@router.delete("/api/draft")
def draft_discard(request: Request) -> dict:
    write_guard(request)
    return draft.discard()


@router.get("/api/draft/result")
def draft_result() -> dict:
    """The draft: the kinds, the concepts with their meaning, place and evidence, and the relations."""
    return draft.result()


class ClearBody(BaseModel):
    files: bool = True
    terms: bool = True


@router.get("/api/draft/made")
def draft_made() -> dict:
    """What a draft has left behind: the draft, the files written from it, the terms it added."""
    return draft.made()


@router.post("/api/draft/clear")
def draft_clear(body: ClearBody, request: Request) -> dict:
    """Start fresh: the draft goes; if wanted, so do the ontology files written from it (to the workspace's trash) and
    the terms it added to the vocabulary, with their places in the taxonomy."""
    write_guard(request)
    from ontodesk.api.files import delete_file
    got = draft.made()
    out = {"files": [], "terms": 0, "kept": None, "problems": []}
    if body.terms and got["terms"]:
        r = draft.clear_terms(got["terms"])
        out["terms"], out["kept"] = r["removed"], r["kept"]
    if body.files:
        for f in got["files"]:
            try:
                delete_file(f["id"], request)
                out["files"].append(f["name"])
            except Exception as err:                  # noqa: BLE001  (one file that cannot go does not stop the rest)
                out["problems"].append(f"{f['name']}: {getattr(err, 'detail', None) or err}")
    draft.discard()
    if body.files and body.terms:
        draft.forget_written()
    return out


class CoverBody(BaseModel):
    kinds: list[dict]
    relations: list[dict] = []
    attributes: list[dict] = []
    gaps: list[dict] = []


@router.post("/api/draft/gaps")
def draft_gaps(body: CoverBody) -> dict:
    """Kinds, relations and attributes the model proposes so that the open parts of the questions can be answered."""
    return draft.close_gaps(body.model_dump())


@router.post("/api/draft/coverage")
def draft_coverage(body: CoverBody) -> dict:
    """Whether the questions are covered by the draft as it stands on the page (after the person's changes)."""
    return draft.coverage_again(body.model_dump())


@router.post("/api/draft/write", status_code=201)
def draft_write(body: WriteBody, request: Request) -> dict:
    """Write what the person confirmed as a new ontology file, and, if wanted, as terms of the vocabulary too."""
    write_guard(request)
    return draft.write(body.model_dump())


@router.post("/api/draft/preview")
def draft_preview(body: WriteBody) -> dict:
    """The Turtle that Write would put into the file, as the draft stands on the page. Nothing is written."""
    return draft.write(body.model_dump(), dry=True)


@router.post("/api/draft/cleanup", status_code=202)
def draft_cleanup(body: FieldBody, request: Request) -> dict:
    """Let the model go through the vocabulary: which terms are concepts of the field, which are only wording."""
    write_guard(request)
    return draft.cleanup_start(body.field)


@router.get("/api/draft/cleanup")
def draft_cleanup_state() -> dict:
    return draft.cleanup_state()
