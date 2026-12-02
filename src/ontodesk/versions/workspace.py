"""
Workspace folder support: finding .ttl files in a folder on disk (typically a Git checkout),
deciding which of them may be edited, writing files safely, and keeping unsaved drafts.

A workspace file's id is derived from its path relative to the workspace root, so it stays the same
when the file's content changes. Optional settings live in `.ontodesk.toml` at the workspace root:

    protected = ["canonical/*.ttl"]        # never editable from the app
    generated = ["generated/*.ttl"]   # editable, but shown with a warning
"""

from __future__ import annotations

from dataclasses import dataclass
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import time

try:  # Python 3.11+
    import tomllib
except ImportError:  # pragma: no cover
    tomllib = None

CONFIG_NAME = ".ontodesk.toml"
SKIP_DIRS = {"node_modules", "__pycache__", "venv", ".venv"}
MAX_WORKSPACE_FILES = 5000


@dataclass(frozen=True)
class FileInfo:
    id: str
    source: str            # "upload" | "workspace"
    path: Path
    name: str              # display name (workspace: path relative to the root)
    base: str              # base IRI used to resolve relative IRIs
    protected: bool = False
    generated: bool = False


def workspace_id(rel: str) -> str:
    return hashlib.sha256(("ws:" + rel).encode("utf-8")).hexdigest()[:12]


def _matches(rel: str, patterns: list[str]) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(rel, p) or fnmatch.fnmatchcase(name, p) for p in patterns)


class Workspace:
    def __init__(self, root: str | os.PathLike | None = None, protect: list[str] | None = None):
        self.root = Path(root).resolve() if root else None
        if self.root is not None and not self.root.is_dir():
            raise ValueError(f"Workspace folder not found: {self.root}")
        self.cli_protect = list(protect or [])
        self._cache: tuple[float, dict[str, FileInfo]] | None = None
        self.config_error: str | None = None

    def _config(self) -> tuple[list[str], list[str]]:
        self.config_error = None
        protected, generated = list(self.cli_protect), []
        cfg = self.root / CONFIG_NAME
        if cfg.is_file():
            try:
                if tomllib is None:
                    raise ValueError("needs Python 3.11+ to read TOML")
                data = tomllib.loads(cfg.read_text(encoding="utf-8"))
                for key, target in (("protected", protected), ("generated", generated)):
                    value = data.get(key, [])
                    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                        raise ValueError(f"'{key}' must be a list of glob patterns")
                    target.extend(value)
            except Exception as err:
                # a broken config must not silently unprotect files: protect everything until it is fixed
                self.config_error = f"{CONFIG_NAME}: {err}"
                protected = ["*"]
        return protected, generated

    def files(self, max_age: float = 2.0) -> dict[str, FileInfo]:
        if self.root is None:
            return {}
        now = time.monotonic()
        if self._cache and now - self._cache[0] < max_age:
            return self._cache[1]
        protected, generated = self._config()
        out: dict[str, FileInfo] = {}
        for dirpath, dirnames, filenames in os.walk(self.root, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS)
            for fn in sorted(filenames):
                if not fn.lower().endswith(".ttl") or fn.startswith("."):
                    continue
                p = Path(dirpath) / fn
                try:
                    real = p.resolve()
                    real.relative_to(self.root)        # a symlink pointing outside the workspace is ignored
                    if not real.is_file():
                        continue
                except (OSError, ValueError):
                    continue
                rel = p.relative_to(self.root).as_posix()
                fid = workspace_id(rel)
                out[fid] = FileInfo(fid, "workspace", real, rel, real.as_uri(),
                                    protected=_matches(rel, protected), generated=_matches(rel, generated))
                if len(out) >= MAX_WORKSPACE_FILES:
                    break
            if len(out) >= MAX_WORKSPACE_FILES:
                break
        self._cache = (now, out)
        return out

    def invalidate(self) -> None:
        self._cache = None


def atomic_write(path: Path, data: bytes) -> None:
    """Replace `path` with `data` so that a crash leaves either the old or the new file, never half."""
    path = path.resolve()
    tmp = path.with_name(f".{path.name}.ontodesk-tmp")
    mode = None
    try:
        mode = path.stat().st_mode & 0o7777
    except OSError:
        pass
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


class DraftStore:
    """Unsaved operations per file, kept outside the workspace so Git never sees them."""

    def __init__(self, state_dir: str | os.PathLike):
        self.dir = Path(state_dir) / "drafts"

    def _file(self, path: Path) -> Path:
        return self.dir / (hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:20] + ".json")

    def load(self, path: Path) -> dict | None:
        try:
            data = json.loads(self._file(path).read_text(encoding="utf-8"))
            if data.get("path") == str(path) and isinstance(data.get("ops"), list):
                return data
        except (OSError, ValueError):
            pass
        return None

    def save(self, path: Path, base_rev: str, ops: list[dict], redo: list[dict]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"path": str(path), "base_rev": base_rev, "ops": ops, "redo": redo}, ensure_ascii=False)
        atomic_write(self._file(path), payload.encode("utf-8"))

    def drop(self, path: Path) -> None:
        try:
            self._file(path).unlink()
        except OSError:
            pass


VERSIONS_DIR = ".ontodesk"          # inside the workspace; folders starting with a dot are not scanned for .ttl files
MAX_VERSIONS = 5               # earlier versions kept per file, besides the current content


class VersionStore:
    """Earlier contents of workspace files, so a replaced or edited file can be compared and brought back.

    Kept inside the workspace (`.ontodesk/versions/<file id>/`) so the history travels with the folder; a
    `.gitignore` in `.ontodesk` keeps it out of Git.

    A version number belongs to one content. New content (an upload, a save) gets the next number and
    becomes the current version. Going back to an earlier version only moves the "current" marker to it
    and puts its content back in the file: no new number, and the version left behind stays in the list.
    Changes made outside the app (another editor, git pull) are noticed the next time the app touches the
    file and are then kept as a version of their own."""

    def __init__(self, root: Path | None):
        self.root = Path(root) / VERSIONS_DIR if root else None

    def _dir(self, fid: str) -> Path:
        return self.root / "versions" / fid

    @staticmethod
    def _rev(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()[:16]

    def _index(self, fid: str) -> dict:
        try:
            data = json.loads((self._dir(fid) / "index.json").read_text(encoding="utf-8"))
            if isinstance(data.get("versions"), list) and isinstance(data.get("current"), int):
                if data.get("format") != 2:
                    # written by the first release, where going back made a new number: drop the copies it made
                    seen, kept = set(), []
                    for v in sorted(data["versions"], key=lambda v: v["n"]):
                        if v.get("rev") in seen:
                            try:
                                (self._dir(fid) / f"{v['n']}.ttl").unlink()
                            except OSError:
                                pass
                            continue
                        seen.add(v.get("rev"))
                        kept.append({**v, "reason": "uploaded" if "upload" in str(v.get("reason", "")) else ""})
                    data = {"format": 2, "current": data["current"], "versions": kept, "name": data.get("name", "")}
                return data
        except (OSError, ValueError):
            pass
        return {"format": 2, "current": 1, "versions": []}

    def _write(self, fid: str, idx: dict) -> None:
        d = self._dir(fid)
        d.mkdir(parents=True, exist_ok=True)
        ignore = self.root / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
        idx["versions"].sort(key=lambda v: v["n"])
        others = [v for v in idx["versions"] if v["n"] != idx["current"]]
        for old in others[:-MAX_VERSIONS] if len(others) > MAX_VERSIONS else []:
            try:
                (d / f"{old['n']}.ttl").unlink()
            except OSError:
                pass
            idx["versions"].remove(old)
        atomic_write(d / "index.json", json.dumps(idx, indent=1).encode("utf-8"))

    def _store(self, fid: str, idx: dict, n: int, data: bytes, reason: str, saved: str) -> None:
        self._dir(fid).mkdir(parents=True, exist_ok=True)
        atomic_write(self._dir(fid) / f"{n}.ttl", data)
        idx["versions"] = [v for v in idx["versions"] if v["n"] != n]
        idx["versions"].append({"n": n, "saved": saved, "size": len(data), "rev": self._rev(data), "reason": reason})

    def info(self, fid: str) -> dict:
        """{"current": n, "versions": [{"n", "saved", "size", "rev", "reason"} lowest number first]}.
        The current version is in the list only once its content has been stored (after the first change)."""
        if self.root is None:
            return {"current": 1, "versions": []}
        idx = self._index(fid)
        return {"current": idx["current"], "versions": sorted(idx["versions"], key=lambda v: v["n"])}

    def read(self, fid: str, n: int) -> bytes | None:
        if self.root is None or not any(v["n"] == n for v in self._index(fid)["versions"]):
            return None
        try:
            return (self._dir(fid) / f"{n}.ttl").read_bytes()
        except OSError:
            return None

    def _sync(self, fid: str, idx: dict, on_disk: bytes, saved: str) -> None:
        """Make the index agree with what is in the file right now."""
        rev = self._rev(on_disk)
        cur = next((v for v in idx["versions"] if v["n"] == idx["current"]), None)
        if cur is not None and cur["rev"] == rev:
            return
        same = next((v for v in idx["versions"] if v["rev"] == rev), None)
        if same is not None:                      # the file holds the content of a version we already have
            idx["current"] = same["n"]
        elif cur is None:                         # first time this file's content is stored
            self._store(fid, idx, idx["current"], on_disk, "first version" if not idx["versions"] else "", saved)
        else:                                     # changed by another program since the app last wrote it
            n = max(v["n"] for v in idx["versions"]) + 1
            self._store(fid, idx, n, on_disk, "changed outside the app", saved)
            idx["current"] = n

    def reconcile(self, fid: str, name: str, read_file, saved: str) -> None:
        """For a file that has versions: make the index agree with the file as it is now (the app may have been
        updated, or the file changed by another program). Does nothing for a file without versions."""
        if self.root is None or not (self._dir(fid) / "index.json").exists():
            return
        idx = self._index(fid)
        if not idx["versions"]:
            return
        try:
            before = json.dumps(json.loads((self._dir(fid) / "index.json").read_text(encoding="utf-8")), sort_keys=True)
        except (OSError, ValueError):
            before = ""
        try:
            self._sync(fid, idx, read_file(), saved)
        except OSError:
            return
        idx["name"] = name
        if json.dumps(idx, sort_keys=True) != before:
            self._write(fid, idx)

    def add(self, fid: str, name: str, on_disk: bytes | None, new: bytes, reason: str, saved: str, make_current: bool = True) -> int:
        """Record `new` as the next version (the file is about to be given this content). `on_disk` is what the
        file holds now; it is stored first if it is not yet. Returns the current version number afterwards."""
        if self.root is None:
            return 1
        idx = self._index(fid)
        if on_disk is not None:
            self._sync(fid, idx, on_disk, saved)
        existing = next((v for v in idx["versions"] if v["rev"] == self._rev(new)), None)
        if existing is not None:                  # this exact content is already a version: use it, no new number
            if make_current:
                idx["current"] = existing["n"]
        else:
            n = max([v["n"] for v in idx["versions"]] + [idx["current"] if on_disk is not None else 0]) + 1
            self._store(fid, idx, n, new, reason, saved)
            if make_current:
                idx["current"] = n
        idx["name"] = name
        self._write(fid, idx)
        return idx["current"]

    def switch(self, fid: str, name: str, on_disk: bytes, n: int, saved: str) -> bytes | None:
        """Make version `n` the current one and return its content (None if it is not kept)."""
        if self.root is None:
            return None
        idx = self._index(fid)
        self._sync(fid, idx, on_disk, saved)
        if not any(v["n"] == n for v in idx["versions"]):
            return None
        data = self.read(fid, n)
        if data is None:
            return None
        idx["current"] = n
        idx["name"] = name
        self._write(fid, idx)
        return data
