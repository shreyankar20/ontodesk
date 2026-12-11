"""Endpoints for the vocabulary: terms with a definition, other names, a source and a status."""

from __future__ import annotations

from fastapi import APIRouter, File, Request, Response, UploadFile
from pydantic import BaseModel

from ontodesk.core import promote, store, vocab, vocab_export
from ontodesk.core.store import ApiError, write_guard

router = APIRouter()
MAX_IMPORT = 20 * 1024 * 1024


class TermBody(BaseModel):
    iri: str | None = None
    label: str | None = None
    definition: str | None = None
    alt: list[str] | None = None
    source: str | None = None
    status: str | None = None
    namespace: str | None = None


class ManyBody(BaseModel):
    iris: list[str]
    status: str | None = None


class MergeBody(BaseModel):
    keep: str
    drop: list[str]


class ImportBody(BaseModel):
    terms: list[dict]
    namespace: str | None = None
    source: str = ""


class TextBody(BaseModel):
    text: str


@router.get("/api/vocab")
def vocab_list() -> dict:
    return vocab.listing()


class FileNameBody(BaseModel):
    name: str


@router.get("/api/vocab/files")
def vocab_files() -> dict:
    """The vocabulary files of the workspace and the one being worked on."""
    name, have = vocab.current(), vocab.files()
    return {"file": name, "files": sorted({*have, name}, key=str.lower), "none": not have}       # none: no vocabulary file has been named yet


@router.post("/api/vocab/file")
def vocab_use(body: FileNameBody) -> dict:
    """Work on another vocabulary file of the workspace."""
    return vocab.use(body.name)


@router.put("/api/vocab/file")
def vocab_rename_file(body: FileNameBody, request: Request) -> dict:
    """Give the vocabulary file being worked on another name."""
    write_guard(request)
    return vocab.rename_file(body.name)


@router.delete("/api/vocab/file")
def vocab_delete_file(request: Request) -> dict:
    """Move the vocabulary file being worked on to the trash of the workspace."""
    write_guard(request)
    return vocab.delete_file()


@router.post("/api/vocab/files", status_code=201)
def vocab_new_file(body: FileNameBody, request: Request) -> dict:
    """A new, empty vocabulary file under the name given; it becomes the one being worked on."""
    write_guard(request)
    return vocab.create(body.name)


@router.post("/api/vocab/terms", status_code=201)
def vocab_add(body: TermBody, request: Request) -> dict:
    write_guard(request)
    return vocab.add(body.model_dump(exclude={"iri", "namespace"}), body.namespace)


@router.put("/api/vocab/terms")
def vocab_update(body: TermBody, request: Request) -> dict:
    write_guard(request)
    if not body.iri:
        raise ApiError(422, "bad_request", "Say which term.")
    return vocab.update(body.iri, body.model_dump(exclude={"iri", "namespace"}))


@router.post("/api/vocab/remove")
def vocab_remove(body: ManyBody, request: Request) -> dict:
    write_guard(request)
    return vocab.remove(body.iris)


class ClearBody(BaseModel):
    waiting: bool = False


@router.post("/api/vocab/clear")
def vocab_clear(body: ClearBody, request: Request) -> dict:
    """Empty the vocabulary and with it the taxonomy; on request also the list of terms waiting to be reviewed."""
    write_guard(request)
    out = vocab.clear()
    if body.waiting:
        from ontodesk.core import readings
        try:
            readings.stop()
            readings.discard()
            out["waiting"] = True
        except Exception:                             # noqa: BLE001  (the vocabulary is cleared either way)
            out["waiting"] = False
    return out


@router.post("/api/vocab/status")
def vocab_status(body: ManyBody, request: Request) -> dict:
    write_guard(request)
    return vocab.set_status(body.iris, body.status or "")


@router.get("/api/vocab/duplicates")
def vocab_duplicates() -> dict:
    return vocab.duplicates()


@router.post("/api/vocab/merge")
def vocab_merge(body: MergeBody, request: Request) -> dict:
    write_guard(request)
    return vocab.merge(body.keep, body.drop)


@router.post("/api/vocab/import/read")
async def vocab_import_read(request: Request, file: UploadFile = File(...)) -> dict:
    """What a spreadsheet, a SKOS file or a text file would bring in. Nothing is added yet."""
    write_guard(request)
    data = await file.read(MAX_IMPORT + 1)
    if len(data) > MAX_IMPORT:
        raise ApiError(413, "too_large", "That file is larger than 20 MB.")
    return vocab.read_import(file.filename or "terms.txt", data)


@router.post("/api/vocab/import/text")
def vocab_import_text(body: TextBody, request: Request) -> dict:
    """Glossary lines from pasted text."""
    write_guard(request)
    return vocab.read_import("pasted.txt", body.text.encode("utf-8"))


@router.post("/api/vocab/import", status_code=201)
def vocab_import(body: ImportBody, request: Request) -> dict:
    write_guard(request)
    return vocab.bring_in(body.terms, body.namespace, body.source)


class ExportBody(BaseModel):
    kind: str = "xlsx"
    iris: list[str] | None = None
    folder: str = ""
    replace: bool = False
    broader: bool = False


class ReimportBody(BaseModel):
    new: list[dict] = []
    changed: list[dict] = []


@router.post("/api/vocab/export")
def vocab_export_file(body: ExportBody) -> Response:
    """The vocabulary as a workbook, as CSV, or as the SKOS file it is kept in. `iris` narrows it to some terms."""
    name, content, media = vocab_export.build(body.kind, body.iris, body.broader)
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/api/vocab/export/save")
def vocab_export_save(body: ExportBody, request: Request) -> dict:
    """Write the export into a folder on this computer."""
    write_guard(request)
    if not store.LOCAL_FILES:
        raise ApiError(403, "no_local_files", "This app was not started with access to files on this machine.")
    return vocab_export.save(body.folder, body.kind, body.iris, body.replace, body.broader)


@router.post("/api/vocab/reimport", status_code=201)
def vocab_reimport(body: ReimportBody, request: Request) -> dict:
    """Apply the rows of an exported workbook that came back changed, as far as the user ticked them."""
    write_guard(request)
    return vocab_export.apply(body.new, body.changed)


class PlanBody(BaseModel):
    iris: list[str] | None = None


class PromoteBody(BaseModel):
    items: list[dict]
    pairs: list[dict] = []
    target: dict = {}


@router.get("/api/vocab/ontology/links")
def vocab_ontology_links() -> dict:
    """How many terms have been added to an ontology: for Home."""
    return {"linked": promote.linked_count()}


@router.post("/api/vocab/ontology/plan")
def vocab_ontology_plan(body: PlanBody) -> dict:
    """What adding terms to an ontology would do: the kind proposed for each term, what is there already, where it can go."""
    return promote.plan(body.iris)


@router.post("/api/vocab/ontology", status_code=201)
def vocab_ontology_write(body: PromoteBody, request: Request) -> dict:
    """Write the confirmed terms into an ontology file of the workspace, as classes, properties or individuals."""
    write_guard(request)
    return promote.write(body.items, body.pairs, body.target)
