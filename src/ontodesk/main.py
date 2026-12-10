"""The web application: the page, its static files, the API routers, and the command line that starts the server."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ontodesk import __version__
from ontodesk.api import assistant, data, draft, editing, exchange, files, git, local, publish, questions, readings, reason, taxonomy, versions, view, vocab, workspaces
from ontodesk.core import store
from ontodesk.settings import BASE_DIR, INDEX_HTML, STATIC_DIR, WEB_DIR
from ontodesk.versions import spaces
from ontodesk.versions.tracking import migrate_uploads, track_file

app = FastAPI(title="OntoDesk", version=__version__)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def _fresh_assets(request: Request, call_next):
    """The page and its scripts / styles must be checked with the server on every load. Without this a browser
    keeps using its stored copy after the app is updated, and new screens show up unstyled or half-working.
    (The check is cheap: an unchanged file is answered with "not modified".)"""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def _assets_stamp() -> str:
    """Changes whenever a file of the page changes; the page puts it on its script and style addresses."""
    newest = max((p.stat().st_mtime_ns for p in WEB_DIR.rglob("*") if p.is_file()), default=0)
    return format(newest // 1_000_000, "x")


@app.get("/", include_in_schema=False)
def index() -> HTMLResponse:
    return HTMLResponse(INDEX_HTML.read_text(encoding="utf-8").replace("{{assets}}", _assets_stamp()).replace("{{version}}", __version__))


@app.exception_handler(store.ApiError)
async def _api_error(_: Request, err: store.ApiError) -> JSONResponse:
    return JSONResponse({"detail": err.detail, "code": err.code, **err.extra}, status_code=err.status)


for _module in (files, view, editing, versions, exchange, local, workspaces, data, reason, git, vocab, taxonomy, publish, assistant, readings, draft, questions):
    app.include_router(_module.router)

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def start_up(workspace_dir: Path, protect: list[str] | None = None, state_dir: str | None = None,
             export_dir: str | None = None, local_files: bool = False) -> None:
    """Point the app at its folders and bring the version history in line with the files as they are now."""
    workspace_dir.mkdir(parents=True, exist_ok=True)
    store.configure(str(workspace_dir), protect or [], state_dir, export_dir, os.environ.get("ONTODESK_EXPORT_LABEL"), local_files)
    moved = migrate_uploads()
    if moved:
        print(f"Moved {moved} earlier upload{'s' if moved != 1 else ''} into the workspace.")
    for f in store.WORKSPACE.files().values():          # version lists follow the files as they are now
        track_file(f.id, f.name, f.base, f.path)
    spaces.open_last()                                   # the workspace that was in use when the app was closed
    print(f"Workspace: {store.WORKSPACE.root} ({len(store.WORKSPACE.files())} .ttl files)")
    print(f"Ontology folder for export: {store.EXPORT_ROOT or 'none'}")
    print(f"Files on this machine: {'can be opened from anywhere' if store.LOCAL_FILES else 'not available (upload only)'}")


def cli() -> None:
    import uvicorn

    parser = argparse.ArgumentParser(prog="ontodesk", description="OntoDesk")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--workspace", default=os.environ.get("ONTODESK_WORKSPACE"), metavar="DIR",
                        help="folder of .ttl files to browse and edit in place; uploads are stored here too "
                             "(default: a `workspace` folder in the project folder, created if missing)")
    parser.add_argument("--protect", action="append", default=[], metavar="GLOB",
                        help="workspace files that must never be edited (repeatable), in addition to .ontodesk.toml")
    parser.add_argument("--export-dir", default=os.environ.get("ONTODESK_EXPORT"), metavar="DIR",
                        help="folder with the actual ontology files (e.g. a Git checkout). A workspace file can be exported "
                             "to the file of the same name there, and updated from it, when the user asks")
    parser.add_argument("--local-files", action=argparse.BooleanOptionalAction, default=None,
                        help="let the app open files from anywhere on this machine and export back to them. Default: on when "
                             "the server only listens on this computer (127.0.0.1), off otherwise; ONTODESK_LOCAL_FILES=0/1 overrides")
    parser.add_argument("--state-dir", default=os.environ.get("ONTODESK_STATE_DIR"), metavar="DIR",
                        help="where unsaved drafts are kept (default: ~/.local/state/ontodesk)")
    args = parser.parse_args()
    local_files = args.local_files
    if local_files is None:
        env = os.environ.get("ONTODESK_LOCAL_FILES")
        local_files = env == "1" if env in ("0", "1") else args.host in ("127.0.0.1", "localhost", "::1")
    # no workspace given: use (and create) a `workspace` folder in the project folder, so uploads have a home
    start_up(Path(args.workspace) if args.workspace else BASE_DIR / "workspace", args.protect, args.state_dir, args.export_dir, local_files)
    print(f"OntoDesk running at http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    cli()
