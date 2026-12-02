"""
Versions of single terms (nodes), kept next to the file versions.

A term's content is what the file says about it itself: its properties and its relations to other terms
(the statements with the term as subject). Statements of other terms that point at it are not part of it,
so a term does not get a new version because something else changed.

The same rule as for files applies: a version number belongs to one content. When a file's content changes
(upload, save, switching the file to another version, a change made outside the app), every term whose
content is now different either gets the next number or, if it is back at a content it had before, has its
"current" marker moved to that version. A term that never changed has no entry: it is at version 1.

The log keeps each version's statements, so a term's history stays available after the file versions that
contained it have been dropped. Per term, the current version and MAX_VERSIONS others are kept.

Stored in `<workspace>/.ontodesk/versions/<file id>/nodes.json`.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ontodesk.versions.workspace import atomic_write, MAX_VERSIONS, VERSIONS_DIR


def plain(key: tuple) -> list:
    """A statement key as JSON: ("out", p, "lit", (v, lang, dt)) -> ["out", p, "lit", [v, lang, dt]]."""
    return [key[0], key[1], key[2], list(key[3]) if isinstance(key[3], tuple) else key[3]]


def keyed(item: list) -> tuple:
    return (item[0], item[1], item[2], tuple(item[3]) if isinstance(item[3], list) else item[3])


def signature(keys) -> str:
    return hashlib.sha256(json.dumps(sorted(plain(k) for k in keys), ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


class NodeLog:
    def __init__(self, workspace_root: Path | None):
        self.root = Path(workspace_root) / VERSIONS_DIR / "versions" if workspace_root else None

    def _path(self, fid: str) -> Path:
        return self.root / fid / "nodes.json"

    def exists(self, fid: str) -> bool:
        return self.root is not None and self._path(fid).exists()

    def load(self, fid: str) -> dict:
        if self.root is not None:
            try:
                data = json.loads(self._path(fid).read_text(encoding="utf-8"))
                if isinstance(data.get("nodes"), dict):
                    return data
            except (OSError, ValueError):
                pass
        return {"nodes": {}}

    def _save(self, fid: str, data: dict) -> None:
        self._path(fid).parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self._path(fid), json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    def entry(self, fid: str, node: str) -> dict | None:
        return self.load(fid)["nodes"].get(node)

    def record(self, fid: str, old: dict, new: dict, reason: str, when: str, file_version: int) -> int:
        """`old` and `new` map each term to the set of its own statements, before and after a change of the
        file's content. Updates the log for every term that differs; returns how many did."""
        if self.root is None:
            return 0
        data = self.load(fid)
        nodes = data["nodes"]
        changed = 0
        empty = frozenset()
        for node in set(old) | set(new):
            a, b = old.get(node, empty), new.get(node, empty)
            if a == b:
                continue
            changed += 1
            e = nodes.get(node)
            if e is None:
                e = nodes[node] = {"current": None, "versions": []}
                if a:       # the content it had until now becomes version 1
                    e["versions"].append({"n": 1, "sig": signature(a), "saved": "", "reason": "first version", "file_version": None,
                                          "statements": sorted(plain(k) for k in a)})
                    e["current"] = 1
            if not b:       # the term is no longer in the file; its versions stay
                e["current"] = None
                e["removed"] = {"saved": when, "reason": reason, "file_version": file_version}
            else:
                sig = signature(b)
                same = next((v for v in e["versions"] if v["sig"] == sig), None)
                if same is not None:
                    e["current"] = same["n"]
                else:
                    n = max([v["n"] for v in e["versions"]] + [0]) + 1
                    e["versions"].append({"n": n, "sig": sig, "saved": when, "reason": reason if (a or e["versions"]) else "added: " + reason,
                                          "file_version": file_version, "statements": sorted(plain(k) for k in b)})
                    e["current"] = n
                e.pop("removed", None)
            e["versions"].sort(key=lambda v: v["n"])
            others = [v for v in e["versions"] if v["n"] != e["current"]]
            for drop in others[:-MAX_VERSIONS] if len(others) > MAX_VERSIONS else []:
                e["versions"].remove(drop)
        data["file_version"] = file_version
        self._save(fid, data)
        return changed

    def touch(self, fid: str, file_version: int) -> None:
        """Create the (empty) log so a file is known to be tracked from now on."""
        if self.root is not None and not self._path(fid).exists():
            self._save(fid, {"nodes": {}, "file_version": file_version})
