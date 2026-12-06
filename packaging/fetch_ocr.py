"""Fetch the model that recognises Latin script in pictures (English and German with umlauts).

    python packaging/fetch_ocr.py

Writes two small files into src/ontodesk/data/assets/ocr/, where the app looks for them and from where
packaging/build.py takes them into the desktop app. The Docker image fetches the same files itself. Without them
the app still reads pictures, with the library's own model, which loses spaces and umlauts in German.
Keep the addresses and checksums in step with the Dockerfile.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import sys
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "src" / "ontodesk" / "data" / "assets" / "ocr"
BASE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/"
FILES = {
    "latin_PP-OCRv5_rec_mobile.onnx": ("onnx/PP-OCRv5/rec/latin_PP-OCRv5_rec_mobile.onnx", "b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a"),
    "ppocrv5_latin_dict.txt": ("paddle/PP-OCRv5/rec/latin_PP-OCRv5_rec_mobile/ppocrv5_latin_dict.txt", "3c0a8a79b612653c25f765271714f71281e4e955962c153e272b7b8c1d2b13ff"),
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    for name, (path, want) in FILES.items():
        to = TARGET / name
        if to.is_file() and sha256(to) == want:
            print("have", name)
            continue
        print("fetching", BASE + path, flush=True)
        req = urllib.request.Request(BASE + path, headers={"User-Agent": "ontodesk-build"})
        tmp = to.with_suffix(to.suffix + ".part")
        with urllib.request.urlopen(req, timeout=300) as res, open(tmp, "wb") as out:      # noqa: S310  (a fixed https address)
            shutil.copyfileobj(res, out)
        got = sha256(tmp)
        if got != want:
            tmp.unlink()
            sys.exit(f"{name}: the checksum is {got}, expected {want}. Nothing was kept.")
        tmp.replace(to)
    print("wrote", TARGET)


if __name__ == "__main__":
    main()
