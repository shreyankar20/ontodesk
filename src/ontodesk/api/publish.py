"""Publish over the web: what there is to hand over, a look at the documentation page, and the package itself."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from ontodesk.core import promote, publish, store
from ontodesk.core.store import ApiError, write_guard

router = APIRouter()


class PublishBody(BaseModel):
    version: str = ""
    notes: str = ""
    parts: dict = {}
    folder: str = ""
    tag: bool = False
    replace: bool = False


@router.get("/api/publish")
def publish_contents() -> dict:
    return publish.contents()


@router.post("/api/publish/preview")
def publish_preview(body: PublishBody) -> Response:
    """The documentation page as it would go into the package. Nothing is written or noted."""
    want = body.parts.get("ontology")
    files = [f for f in promote._ontology_files() if want is None or f["id"] in set(want)]
    page = publish.document(publish._check(body.version or "draft"), body.notes, files, with_vocabulary=bool(body.parts.get("vocabulary", True)))
    return Response(page, media_type="text/html; charset=utf-8")


@router.post("/api/publish")
def publish_download(body: PublishBody, request: Request) -> Response:
    """Make the package and hand it over as a download. It is noted in the workspace; with `tag`, the commit is marked."""
    write_guard(request)
    name, data, record = publish.publish(body.version, body.notes, body.parts, "", body.tag)
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", "X-OntoDesk-Tag": record.get("tag") or "",
                                                                 "X-OntoDesk-Unsaved": str(len(record.get("unsaved") or []))})


@router.post("/api/publish/save", status_code=201)
def publish_save(body: PublishBody, request: Request) -> dict:
    """Make the package and write it into a folder on this computer."""
    write_guard(request)
    if not store.LOCAL_FILES:
        raise ApiError(403, "no_local_files", "This app was not started with access to files on this machine.")
    if not body.folder.strip():
        raise ApiError(400, "bad_path", "Choose a folder first.")
    _, _, record = publish.publish(body.version, body.notes, body.parts, body.folder, body.tag, body.replace)
    return record
