"""Where the nodes of a graph were placed, kept per view (the files shown together), so that an ontology opens in
the shape it was left in and no layout has to be computed again. Kept in the workspace's own folder; it is no part
of the ontology and nothing depends on it: a missing or broken record only means the layout is computed afresh."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ontodesk.core import store
from ontodesk.versions.workspace import atomic_write

MAX_NODES = 6000                  # per view; a larger graph is laid out each time (its schema view is small anyway)
MAX_VIEWS = 40                    # the oldest records make room


def _folder() -> Path | None:
    root = store.WORKSPACE.root
    return Path(root) / ".ontodesk" / "layouts" if root is not None else None


def _path(files: list[str]) -> Path | None:
    folder = _folder()
    if folder is None or not files:
        return None
    return folder / (hashlib.sha256(",".join(sorted(files)).encode("utf-8")).hexdigest()[:20] + ".json")


def read(files: list[str]) -> dict:
    """Node id -> [x, y] for this view; empty when nothing is kept."""
    path = _path(files)
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path is not None and path.is_file() else {}
    except (OSError, ValueError):
        return {}
    places = data.get("positions") if isinstance(data, dict) else None
    return places if isinstance(places, dict) else {}


def write(files: list[str], positions: dict) -> int:
    """Keep the places of the nodes drawn now. Places of nodes not drawn at the moment (a larger graph shown only in
    part) stay as they were."""
    path = _path(files)
    if path is None:
        return 0
    kept = read(files)
    for node, place in positions.items():
        if isinstance(node, str) and isinstance(place, (list, tuple)) and len(place) == 2 and all(isinstance(v, (int, float)) and abs(v) < 1e7 for v in place):
            kept[node] = [round(float(place[0]), 1), round(float(place[1]), 1)]
    if len(kept) > MAX_NODES:
        return 0
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, json.dumps({"positions": kept}, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        records = sorted(path.parent.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in records[MAX_VIEWS:]:
            old.unlink(missing_ok=True)
    except OSError:
        return 0                                  # a workspace that cannot be written: the layout is simply not kept
    return len(kept)


def forget(files: list[str]) -> None:
    path = _path(files)
    if path is not None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
