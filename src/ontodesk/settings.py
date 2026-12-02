"""Where the app's own files are."""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
# The project folder: holds the default `workspace` (and `uploads` from earlier releases).
# In a source checkout this is the repository root; ONTODESK_HOME overrides it.
BASE_DIR = Path(os.environ["ONTODESK_HOME"]).resolve() if os.environ.get("ONTODESK_HOME") else PACKAGE_DIR.parents[1]
WEB_DIR = PACKAGE_DIR / "web"
INDEX_HTML = WEB_DIR / "index.html"
STATIC_DIR = WEB_DIR / "static"
