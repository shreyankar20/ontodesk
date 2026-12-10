"""A zip file of documents: which of the files inside can be read for terms, in whatever folders they lie.

Nothing is unpacked onto the disk. The files are named and counted first, then read one at a time, so a large
archive does not have to fit into memory. A zip is something a stranger made: what it says about itself (sizes,
names) is checked, and what cannot be right is left out or refused."""

from __future__ import annotations

import io
import zipfile
from pathlib import PurePosixPath
from typing import Callable, Iterator

from ontodesk.core.store import ApiError

MAX_ZIP = 500 * 1024 * 1024            # an archive handed over
MAX_FILE = 20 * 1024 * 1024            # one document inside it, as for a document handed over by itself
MAX_INNER_ZIP = 100 * 1024 * 1024      # a zip inside the zip
MAX_ENTRIES = 5000                     # entries looked at; an archive with more is not a folder of documents
DEPTH = 2                              # zips inside zips are opened this far
_NOISE = ("__macosx", ".ds_store", "thumbs.db", "desktop.ini")


def is_zip(name: str) -> bool:
    return name.lower().endswith(".zip")


def _label(path: str) -> str:
    """The path inside the archive as a name to show: forward slashes, no way out of the folder, not too long."""
    parts = [p for p in PurePosixPath(path.replace("\\", "/")).parts if p not in ("", ".", "..", "/")]
    text = "/".join(parts)
    return text if len(text) <= 160 else "…" + text[-159:]


def _noise(path: str) -> bool:
    parts = [p.lower() for p in PurePosixPath(path.replace("\\", "/")).parts]
    return any(p in _NOISE or p.startswith("._") or (p.startswith(".") and p not in (".", "..")) or p.startswith("~$") for p in parts)


def _open(source, name: str) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(source)
    except (zipfile.BadZipFile, OSError, ValueError) as err:
        raise ApiError(422, "bad_zip", f"{name} cannot be opened: it is not a zip file, or it is damaged.") from err


def _read(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes | None:
    """One file of the archive, or None when it turns out larger than it said (a file made to blow up)."""
    with zf.open(info) as f:
        data = f.read(limit + 1)
    return None if len(data) > limit else data


def walk(source, name: str, kinds: tuple[str, ...], *, _depth: int = 0, _prefix: str = "", _seen: list[int] | None = None) -> Iterator[tuple[str, Callable[[], bytes] | None, str]]:
    """Every file in the archive, folders and inner zips included: (name to show, how to get it, why it is left out).
    Exactly one of the last two is set. Files of no interest to anybody (system files) are passed over in silence."""
    seen = _seen if _seen is not None else [0]
    zf = _open(source, name)
    for info in zf.infolist():
        if info.is_dir():
            continue
        seen[0] += 1
        if seen[0] > MAX_ENTRIES:
            raise ApiError(413, "too_many", f"{name} holds more than {MAX_ENTRIES:,} files. Hand over a smaller archive.")
        if _noise(info.filename):
            continue
        label = _label(_prefix + info.filename)
        if not label:
            continue
        if info.flag_bits & 0x1:
            raise ApiError(422, "locked_zip", f"{name} is protected by a password. Unpack it and hand over the files.")
        low = info.filename.lower()
        if low.endswith(".zip"):
            if _depth + 1 > DEPTH:
                yield label, None, "an archive inside an archive inside an archive: not opened"
            elif info.file_size > MAX_INNER_ZIP:
                yield label, None, "an inner archive larger than 100 MB"
            else:
                inner = _read(zf, info, MAX_INNER_ZIP)
                if inner is None:
                    yield label, None, "larger than it says it is"
                    continue
                try:
                    yield from walk(io.BytesIO(inner), label, kinds, _depth=_depth + 1, _prefix=label + "/", _seen=seen)
                except ApiError as err:
                    if err.code == "too_many":
                        raise
                    yield label, None, "cannot be opened"
            continue
        if not low.endswith(kinds):
            yield label, None, "this kind of file is not read"
        elif info.file_size > MAX_FILE:
            yield label, None, "larger than 20 MB"
        elif info.file_size == 0:
            yield label, None, "empty"
        else:
            def get(zf=zf, info=info) -> bytes:
                data = _read(zf, info, MAX_FILE)
                return data if data is not None else b""        # larger than it said: treated as empty, so it is not read
            yield label, get, ""


def look(source, name: str, kinds: tuple[str, ...]) -> dict:
    """What an archive holds, without reading the documents: how many can be read, in how many folders, and what is left out."""
    names, left = [], []
    for label, get, why in walk(source, name, kinds):
        (names if get else left).append(label if get else {"name": label, "why": why})
    folders = {n.rsplit("/", 1)[0] for n in names if "/" in n}
    return {"name": name, "files": len(names), "folders": len(folders), "names": names[:400], "leftOut": left[:400], "leftOutCount": len(left)}
