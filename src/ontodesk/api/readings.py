"""Endpoints for reading several files for terms in the background, and the one list to go through afterwards."""

from __future__ import annotations

from fastapi import APIRouter, File, Request, UploadFile
from pydantic import BaseModel

from ontodesk.core import readings
from ontodesk.core.store import ApiError, write_guard

router = APIRouter()
MAX_READ = 20 * 1024 * 1024


class ApplyBody(BaseModel):
    items: list[dict]


class IdsBody(BaseModel):
    ids: list[str]


@router.get("/api/readings")
def readings_state() -> dict:
    """Where the reading stands: each file, how far the whole is, how many terms wait to be gone through."""
    return readings.state()


@router.post("/api/readings", status_code=202)
async def readings_add(request: Request, files: list[UploadFile] = File(...), plain: bool = False) -> dict:
    """Put files in the queue. The reading runs in the background; a reading under way takes the new files too."""
    write_guard(request)
    got = []
    for f in files:
        data = await f.read(MAX_READ + 1)
        if len(data) > MAX_READ:
            raise ApiError(413, "too_large", f"{f.filename} is larger than 20 MB.")
        got.append((f.filename or "file.txt", data))
    return readings.add(got, plain)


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
