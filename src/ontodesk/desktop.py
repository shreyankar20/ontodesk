"""The desktop app: the same application in its own window, with the computer's own Open and Save dialogs.

The server runs inside this program on a free port that only this computer can reach. The window shows the
page; when the page needs a file, it asks this program, which opens the system dialog and hands back the path.
"""

from __future__ import annotations

import os
from pathlib import Path
import socket
import sys
import threading
import time

APP_NAME = "OntoDesk"
FILE_TYPES = ("Turtle files (*.ttl;*.turtle;*.n3;*.nt)", "All files (*.*)")


def data_dir() -> Path:
    """Where the app keeps its workspace and unsaved drafts: the user's own application-data folder."""
    if os.environ.get("ONTODESK_DATA_DIR"):
        return Path(os.environ["ONTODESK_DATA_DIR"])
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "ontodesk"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Api:
    """What the page can ask the desktop program for (reachable in the page as window.pywebview.api)."""

    def __init__(self) -> None:
        self._window = None          # underscore: not offered to the page
        self._last_dir = ""

    def pick_path(self, save: bool = False, name: str = "") -> str | None:
        """Show the system's Open (or Save) dialog and return the chosen file's full path, or None."""
        import webview

        kinds = getattr(webview, "FileDialog", None)
        kind = (kinds.SAVE if save else kinds.OPEN) if kinds else (webview.SAVE_DIALOG if save else webview.OPEN_DIALOG)
        picked = self._window.create_file_dialog(kind, directory=self._last_dir, save_filename=name or "", file_types=FILE_TYPES)
        if not picked:
            return None
        path = picked if isinstance(picked, str) else picked[0]
        self._last_dir = str(Path(path).parent)
        return path


def serve(port: int) -> threading.Thread:
    """Start the application's server in the background and wait until it answers."""
    import uvicorn

    from ontodesk.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True, name="ontodesk-server")
    thread.start()
    for _ in range(200):
        if server.started:
            return thread
        if not thread.is_alive():
            break
        time.sleep(0.05)
    raise RuntimeError("The application could not start its server.")


def main() -> None:
    import webview

    from ontodesk.main import start_up

    home = data_dir()
    start_up(home / "workspace", state_dir=str(home / "state"), local_files=True)
    port = free_port()
    serve(port)
    api = Api()
    api._window = webview.create_window(APP_NAME, f"http://127.0.0.1:{port}/", js_api=api, width=1500, height=950, min_size=(1000, 650))
    webview.start()


if __name__ == "__main__":
    main()
