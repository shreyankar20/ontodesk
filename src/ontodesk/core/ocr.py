"""Text in pictures: a scanned page, a screenshot of a table, a slide saved as an image.

The reading is done on this computer by RapidOCR (the PaddleOCR models, run with onnxruntime). Finding where
text stands uses the model that comes with the library. Recognising the letters uses a model for Latin script,
which reads English and German with their umlauts; the one in the library is made for Chinese and English and
loses spaces and umlauts in German. That model is a file fetched once when the app is built
(`packaging/fetch_ocr.py`); where it is missing, the library's own is used and the result says so.

Nothing is sent anywhere."""

from __future__ import annotations

import os
import threading
from pathlib import Path

MODEL = "latin_PP-OCRv5_rec_mobile.onnx"
KEYS = "ppocrv5_latin_dict.txt"
MIN_SCORE = 0.5                # below this the letters are a guess
DPI = 200                      # a page is drawn at this resolution before it is read: lower loses small print
MAX_PIXELS = 3200              # the longer side of a picture handed to the reader
_lock = threading.Lock()
_engine = None
_state = {"latin": False}


def model_dir() -> Path:
    return Path(os.environ.get("ONTODESK_OCR_DIR") or Path(__file__).resolve().parent.parent / "data" / "assets" / "ocr")


def available() -> bool:
    try:
        import rapidocr_onnxruntime                   # noqa: F401
    except Exception:                                 # noqa: BLE001  (also a missing system library the wheel needs)
        return False
    return True


def latin() -> bool:
    """Whether the model for Latin script is there (English and German with umlauts)."""
    d = model_dir()
    return (d / MODEL).is_file() and (d / KEYS).is_file()


def _get():
    global _engine
    with _lock:
        if _engine is None:
            from rapidocr_onnxruntime import RapidOCR
            d = model_dir()
            if latin():
                _engine = RapidOCR(rec_model_path=str(d / MODEL), rec_keys_path=str(d / KEYS))
                _state["latin"] = True
            else:
                _engine = RapidOCR()
        return _engine


def read(image) -> list[dict]:
    """The lines of text in a picture (a PIL image), top to bottom: {text, x0, x1, top, bottom, score}, in pixels."""
    import numpy as np
    w, h = image.size
    if max(w, h) > MAX_PIXELS:                        # a huge picture is made smaller; its text stays readable
        f = MAX_PIXELS / max(w, h)
        image = image.resize((max(1, int(w * f)), max(1, int(h * f))))
    else:
        f = 1.0
    if image.mode != "RGB":
        image = image.convert("RGB")
    # without the step that guesses whether a line stands on its head: pages are upright, and that guess turns good lines into rubbish
    result, _ = _get()(np.asarray(image)[:, :, ::-1], use_cls=False)
    out = []
    for box, text, score in result or []:
        text = " ".join(str(text).split())
        if not text or float(score) < MIN_SCORE:
            continue
        xs, ys = [p[0] / f for p in box], [p[1] / f for p in box]
        out.append({"text": text, "x0": min(xs), "x1": max(xs), "top": min(ys), "bottom": max(ys), "score": float(score)})
    return sorted(out, key=lambda b: (round(b["top"] / 6), b["x0"]))


def words(image, per_pixel: float = 1.0, dx: float = 0.0, dy: float = 0.0) -> list[dict]:
    """What `read` found, in the form the PDF reader uses for words: positions in points, a size from the height of
    the line. `per_pixel` turns pixels into points; `dx`, `dy` move them to where the picture stands on the page."""
    out = []
    for b in read(image):
        height = (b["bottom"] - b["top"]) * per_pixel
        out.append({"text": b["text"], "x0": b["x0"] * per_pixel + dx, "x1": b["x1"] * per_pixel + dx, "top": b["top"] * per_pixel + dy,
                    "bottom": b["bottom"] * per_pixel + dy, "size": round(height * 0.72, 1), "fontname": "", "ocr": True})
    return out


def paragraphs(boxes: list[dict]) -> list[str]:
    """The lines of one picture put together into paragraphs: lines that follow closely and start at the same place
    belong together; a line that reads `Term: meaning` stays by itself."""
    out: list[list[dict]] = []
    for b in boxes:
        prev = out[-1][-1] if out else None
        height = b["bottom"] - b["top"]
        same = prev is not None and 0 <= b["top"] - prev["bottom"] < height * 0.9 and abs(b["x0"] - out[-1][0]["x0"]) < height * 1.5 \
            and not prev["text"].endswith((".", ":", ";", "!", "?")) and ":" not in prev["text"][:40]
        if same:
            out[-1].append(b)
        else:
            out.append([b])
    texts = []
    for group in out:
        text = ""
        for b in group:
            text = text[:-1] + b["text"] if text.endswith("-") and b["text"][:1].islower() else (text + " " + b["text"]).strip()
        texts.append(text)
    return texts


def side_by_side() -> int:
    """How many pictures are read at once: each reading already uses several cores, so half of them, six at most."""
    return max(1, min(6, (os.cpu_count() or 2) // 2))


def used_latin() -> bool:
    return _state["latin"]
