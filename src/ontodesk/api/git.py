"""Endpoints for Git: the state of the workspace's repository, commit, push, pull, and connecting to one."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from ontodesk.core.store import write_guard
from ontodesk.versions import gitrepo

router = APIRouter()


class CommitRequest(BaseModel):
    message: str
    files: list[str] | None = None


class IdentityRequest(BaseModel):
    name: str
    email: str


class RemoteRequest(BaseModel):
    remote: str = ""


class CloneRequest(BaseModel):
    url: str
    folder: str = ""


class PassphraseRequest(BaseModel):
    passphrase: str = ""


@router.post("/api/git/passphrase")
def git_passphrase(req: PassphraseRequest, request: Request) -> dict:
    """Keep the passphrase of the SSH key until the app closes; an empty one forgets it. It is never stored or sent back."""
    write_guard(request)
    gitrepo.set_passphrase(req.passphrase)
    return gitrepo.state()


@router.get("/api/git")
def git_state() -> dict:
    return gitrepo.state()


@router.post("/api/git/commit")
def git_commit(req: CommitRequest, request: Request) -> dict:
    write_guard(request)
    return gitrepo.commit(req.message, req.files)


@router.post("/api/git/fetch")
def git_fetch(request: Request) -> dict:
    write_guard(request)
    return gitrepo.fetch()


@router.post("/api/git/pull")
def git_pull(request: Request) -> dict:
    write_guard(request)
    return gitrepo.pull()


@router.post("/api/git/push")
def git_push(request: Request) -> dict:
    write_guard(request)
    return gitrepo.push()


@router.post("/api/git/identity")
def git_identity(req: IdentityRequest, request: Request) -> dict:
    write_guard(request)
    return gitrepo.identity(req.name, req.email)


@router.post("/api/git/init")
def git_init(req: RemoteRequest, request: Request) -> dict:
    write_guard(request)
    return gitrepo.init(req.remote)


@router.post("/api/git/trust")
def git_trust(request: Request) -> dict:
    write_guard(request)
    return gitrepo.trust()


@router.post("/api/git/remote")
def git_remote(req: RemoteRequest, request: Request) -> dict:
    write_guard(request)
    return gitrepo.set_remote(req.remote)


@router.post("/api/git/clone", status_code=201)
def git_clone(req: CloneRequest, request: Request) -> dict:
    write_guard(request)
    return gitrepo.clone(req.url, req.folder)


class BranchRequest(BaseModel):
    name: str


@router.get("/api/git/branches")
def git_branches() -> dict:
    return gitrepo.branches()


@router.post("/api/git/switch")
def git_switch(req: BranchRequest, request: Request) -> dict:
    write_guard(request)
    return gitrepo.switch(req.name)


@router.post("/api/git/branch")
def git_new_branch(req: BranchRequest, request: Request) -> dict:
    write_guard(request)
    return gitrepo.new_branch(req.name)


@router.get("/api/git/history")
def git_history(limit: int = Query(50, ge=1, le=200), skip: int = Query(0, ge=0), all: bool = Query(False)) -> dict:  # noqa: A002
    return gitrepo.history(limit, skip, all)


@router.get("/api/git/commit/{commit}")
def git_commit_detail(commit: str) -> dict:
    return gitrepo.commit_detail(commit)


@router.get("/api/git/term")
def git_term_history(file: str = Query(...), iri: str = Query(...)) -> dict:
    return gitrepo.term_history(file, iri)


class TermRequest(BaseModel):
    path: str
    iri: str = ""


class ChosenFile(BaseModel):
    path: str
    terms: list[str] | None = None       # None: the whole file; a list: only these terms of it


class ChosenCommit(BaseModel):
    message: str
    files: list[ChosenFile]


@router.get("/api/git/term-diff")
def git_term_diff(path: str = Query(...), iri: str = Query(...)) -> dict:
    return gitrepo.term_diff(path, iri)


@router.post("/api/git/revert-term")
def git_revert_term(req: TermRequest, request: Request) -> dict:
    write_guard(request)
    return gitrepo.revert_term(req.path, req.iri)


@router.post("/api/git/revert-file")
def git_revert_file(req: TermRequest, request: Request) -> dict:
    write_guard(request)
    return gitrepo.revert_file(req.path)


@router.post("/api/git/commit-chosen")
def git_commit_chosen(req: ChosenCommit, request: Request) -> dict:
    write_guard(request)
    return gitrepo.commit_chosen(req.message, [f.model_dump() for f in req.files])


class OtherRequest(BaseModel):
    other: str


class ResolveRequest(BaseModel):
    choices: dict[str, dict[str, str]] = {}          # per file: a side for each term both changed
    whole: dict[str, str] = {}                       # per file: a side for the whole file


class ModeRequest(BaseModel):
    mode: str


@router.post("/api/git/merge")
def git_merge(req: OtherRequest, request: Request) -> dict:
    """Bring a branch into the one you are on."""
    write_guard(request)
    return gitrepo.merge(req.other)


@router.post("/api/git/rebase")
def git_rebase(req: OtherRequest, request: Request) -> dict:
    """Put your commits on top of another branch."""
    write_guard(request)
    return gitrepo.rebase(req.other)


@router.post("/api/git/pull-mode")
def git_pull_mode(req: ModeRequest, request: Request) -> dict:
    write_guard(request)
    return gitrepo.set_pull_mode(req.mode)


@router.get("/api/git/conflicts")
def git_conflicts() -> dict:
    """The unfinished merge or rebase: the files and terms both sides changed, with both versions."""
    return gitrepo.conflicts()


@router.post("/api/git/resolve")
def git_resolve(req: ResolveRequest, request: Request) -> dict:
    """Write the chosen sides and go on."""
    write_guard(request)
    return gitrepo.resolve(req.choices, req.whole)


@router.post("/api/git/continue")
def git_continue(request: Request) -> dict:
    write_guard(request)
    return gitrepo.go_on()


@router.post("/api/git/abort")
def git_abort(request: Request) -> dict:
    """Put everything back to how it was before the merge or rebase started."""
    write_guard(request)
    return gitrepo.abort()
