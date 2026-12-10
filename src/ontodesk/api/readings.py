"""Endpoints for reading several files for terms in the background, and the one list to go through afterwards."""

from __future__ import annotations

from fastapi import APIRouter, File, Request, UploadFile
from pydantic import BaseModel

from pathlib import Path

from ontodesk.core import archives, readings
from ontodesk.core.store import ApiError, write_guard

router = APIRouter()
MAX_READ = 20 * 1024 * 1024


def _zip_size(f: UploadFile) -> None:
    f.file.seek(0, 2)
    size = f.file.tell()
    f.file.seek(0)
    if size > archives.MAX_ZIP:
        raise ApiError(413, "too_large", f"{f.filename} is larger than 500 MB.")


class ApplyBody(BaseModel):
    items: list[dict]


class IdsBody(BaseModel):
    ids: list[str]


async def gather(files: list[UploadFile]) -> tuple[list, list]:
    """The files handed over, a zip taken as the files in it: (name, content or a way to get it), and what is left out with the reason."""
    got, left = [], []
    for f in files:
        name = Path((f.filename or "file.txt").replace("\\", "/")).name
        if archives.is_zip(name):
            # a zip of documents: every readable file in it, in whatever folder; the files are fetched one at a time
            _zip_size(f)
            for label, get, why in archives.walk(f.file, name, readings.KINDS):
                if get:
                    got.append((label, get))
                else:
                    left.append({"name": label, "why": why, "from": name})
            continue
        data = await f.read(MAX_READ + 1)
        if len(data) > MAX_READ:
            raise ApiError(413, "too_large", f"{f.filename} is larger than 20 MB.")
        got.append((name, data))
    if not got and left:
        raise ApiError(422, "empty", f"Nothing in there can be read for terms ({len(left):,} files left out). Read are PDF, Word, PowerPoint, Excel, CSV, HTML and text.")
    return got, left


@router.get("/api/readings")
def readings_state() -> dict:
    """Where the reading stands: each file, how far the whole is, how many terms wait to be gone through."""
    return readings.state()


@router.post("/api/readings", status_code=202)
async def readings_add(request: Request, files: list[UploadFile] = File(...), plain: bool = False) -> dict:
    """Put files in the queue. The reading runs in the background; a reading under way takes the new files too."""
    write_guard(request)
    got, left = await gather(files)
    return readings.add(got, plain, left)


@router.post("/api/readings/look")
def readings_look(request: Request, file: UploadFile = File(...)) -> dict:
    """What a zip holds, before it is read: how many documents, in how many folders, and what would be left out."""
    write_guard(request)
    name = Path((file.filename or "archive.zip").replace("\\", "/")).name
    if not archives.is_zip(name):
        raise ApiError(415, "bad_file", "That is not a zip file.")
    _zip_size(file)
    found = archives.look(file.file, name, readings.KINDS)
    found["most"] = readings.MAX_FILES
    return found


@router.post("/api/readings/stop")
def readings_stop(request: Request) -> dict:
    write_guard(request)
    return readings.stop()


@router.post("/api/readings/resume")
def readings_resume(request: Request) -> dict:
    write_guard(request)
    return readings.resume()


@router.delete("/api/readings/files/{fid}")
def readings_remove(fid: str, request: Request) -> dict:
    write_guard(request)
    return readings.remove(fid)


@router.delete("/api/readings")
def readings_discard(request: Request) -> dict:
    write_guard(request)
    return readings.discard()


@router.get("/api/readings/result")
def readings_result() -> dict:
    return readings.result()


@router.post("/api/readings/apply", status_code=201)
def readings_apply(body: ApplyBody, request: Request) -> dict:
    write_guard(request)
    return readings.apply(body.items)


@router.post("/api/readings/drop")
def readings_drop(body: IdsBody, request: Request) -> dict:
    write_guard(request)
    return readings.drop_rows(body.ids)
