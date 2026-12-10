"""Endpoints for the assistant: its settings, the computer it runs on, and reading files for terms."""

from __future__ import annotations

from fastapi import APIRouter, File, Request, UploadFile
from pydantic import BaseModel

from ontodesk.core import assist_terms, assistant
from ontodesk.core.store import ApiError, write_guard

router = APIRouter()
MAX_READ = 20 * 1024 * 1024


class SettingsBody(BaseModel):
    mode: str | None = None
    url: str | None = None
    model: str | None = None
    key: str | None = None
    auth: str | None = None
    forgetKey: bool = False


class TextBody(BaseModel):
    text: str


class ModelBody(BaseModel):
    model: str


class ApplyBody(BaseModel):
    items: list[dict]
    source: str = ""


@router.get("/api/assistant")
def assistant_state() -> dict:
    """The settings (never the key), what this computer can run, the models the service has, and the note about the organisation."""
    return assistant.state()


@router.put("/api/assistant")
def assistant_save(body: SettingsBody, request: Request) -> dict:
    write_guard(request)
    assistant.save(body.model_dump())
    return assistant.state()


@router.put("/api/assistant/context")
def assistant_context(body: TextBody, request: Request) -> dict:
    write_guard(request)
    return {"context": assistant.set_context(body.text)}


@router.post("/api/assistant/test")
def assistant_test(request: Request) -> dict:
    write_guard(request)
    return assistant.test()


class CheckBody(BaseModel):
    model: str = ""


@router.post("/api/assistant/check")
def assistant_check(body: CheckBody, request: Request) -> dict:
    """One small question to a model, in the form the app uses: does it answer, how fast, and in the right form."""
    write_guard(request)
    return assistant.check(body.model or None)


@router.post("/api/assistant/survey", status_code=202)
def assistant_survey(request: Request) -> dict:
    """Try the models of the service that could do the job, in the background."""
    write_guard(request)
    return assistant.survey()


@router.get("/api/assistant/survey")
def assistant_survey_state() -> dict:
    return assistant.survey_state()


@router.post("/api/assistant/survey/stop")
def assistant_survey_stop(request: Request) -> dict:
    write_guard(request)
    return assistant.survey_stop()


@router.post("/api/assistant/pull", status_code=202)
def assistant_pull(body: ModelBody, request: Request) -> dict:
    """Have the local model service download a model."""
    write_guard(request)
    return assistant.pull(body.model)


@router.post("/api/assistant/terms/read", status_code=202)
async def assistant_read(request: Request, file: UploadFile = File(...), plain: bool = False) -> dict:
    """Read a sheet or a text for terms. Runs in the background; ask /api/assistant/terms for how far it is.
    With `plain` a document is read without the assistant: what it defines itself, and the phrases that look like terms."""
    write_guard(request)
    data = await file.read(MAX_READ + 1)
    if len(data) > MAX_READ:
        raise ApiError(413, "too_large", "That file is larger than 20 MB.")
    return assist_terms.start(file.filename or "pasted.txt", data, plain=plain)


@router.post("/api/assistant/terms/text", status_code=202)
def assistant_read_text(body: TextBody, request: Request) -> dict:
    write_guard(request)
    return assist_terms.start("pasted.txt", body.text.encode("utf-8"))


@router.get("/api/assistant/terms")
def assistant_terms() -> dict:
    return assist_terms.status()


@router.post("/api/assistant/terms/stop")
def assistant_terms_stop(request: Request) -> dict:
    write_guard(request)
    return assist_terms.stop()


@router.post("/api/assistant/terms/apply", status_code=201)
def assistant_terms_apply(body: ApplyBody, request: Request) -> dict:
    """Add what the user accepted. New terms are drafts, marked as suggested."""
    write_guard(request)
    return assist_terms.apply(body.items, body.source)
