"""Where a file is, in the words the person's own file manager understands.

The app often runs somewhere other than where the person looks for files: inside WSL (the person uses Windows
Explorer), or in a container (the folder is a mount). `shown` gives the path to paste there.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath

from ontodesk.core import store

_DRIVE = re.compile(r"^/mnt/([a-zA-Z])(?:/(.*))?$")


def _in_wsl() -> bool:
    return os.name == "posix" and (bool(os.environ.get("WSL_DISTRO_NAME")) or "microsoft" in platform.uname().release.lower())


def windows_form(posix: str, distro: str | None) -> str:
    """A path inside WSL as Windows sees it: a drive for /mnt/c/…, else the share of the distribution."""
    m = _DRIVE.match(posix)
    if m:
        return f"{m.group(1).upper()}:\\" + (m.group(2) or "").replace("/", "\\")
    if not distro:
        return posix
    return f"\\\\wsl$\\{distro}" + posix.replace("/", "\\")


def shown(path) -> str:
    p = Path(path)
    label = os.environ.get("ONTODESK_WORKSPACE_LABEL")
    if label and store.HOME is not None:                 # in a container: the folder on the host, as far as it is known
        try:
            rel = p.relative_to(store.HOME).as_posix()
        except ValueError:
            return str(p)
        whole = label.rstrip("/\\") + ("/" + rel if rel and rel != "." else "")
        if re.match(r"^[A-Za-z]:", whole) or whole.startswith("\\\\"):
            return whole.replace("/", "\\")
        return windows_form(whole, None) if _DRIVE.match(whole) else whole
    if _in_wsl():
        return windows_form(PurePosixPath(p).as_posix(), os.environ.get("WSL_DISTRO_NAME"))
    return str(p)


def can_reveal() -> bool:
    """Whether the app can open the person's file manager: it must run on their own machine, not in a container."""
    if os.environ.get("ONTODESK_WORKSPACE_LABEL") or not store.LOCAL_FILES:
        return False
    return bool(_opener())


def _opener() -> str | None:
    if sys.platform == "win32":
        return "explorer"
    if _in_wsl():
        return shutil.which("explorer.exe") or next((p for p in ("/mnt/c/Windows/explorer.exe",) if Path(p).is_file()), None)
    if sys.platform == "darwin":
        return shutil.which("open")
    return shutil.which("xdg-open")


def reveal(path) -> None:
    """Open the file manager at this file (selected, where the system can do that) or at this folder."""
    p = Path(path)
    tool = _opener()
    if not can_reveal() or tool is None:
        raise store.ApiError(409, "no_file_manager", "The app cannot open a file manager here. Copy the path instead.")
    if not p.exists():
        raise store.ApiError(404, "not_found", "That file is not there (any more).")
    if sys.platform == "win32":
        cmd = [tool, f"/select,{p}"] if p.is_file() else [tool, str(p)]
    elif _in_wsl():
        cmd = [tool, f"/select,{shown(p)}"] if p.is_file() else [tool, shown(p)]
    elif sys.platform == "darwin":
        cmd = [tool, "-R", str(p)] if p.is_file() else [tool, str(p)]
    else:
        cmd = [tool, str(p if p.is_dir() else p.parent)]      # no common way to select a file: its folder is opened
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, cwd="/" if os.name == "posix" else None)
    except OSError as err:
        raise store.ApiError(500, "open_failed", f"The file manager could not be opened: {err.strerror or err}") from err
