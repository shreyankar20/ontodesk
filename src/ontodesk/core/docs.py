"""The text of a document: PDF, Word, PowerPoint, HTML or plain text.

Word and PowerPoint files are zip files of XML, read here with what Python brings along. PDF needs the small
`pypdf` package. Nothing is sent anywhere: the file is read on this computer."""

from __future__ import annotations

import html
import io
import re
import zipfile
from xml.etree import ElementTree

from ontodesk.core.store import ApiError

KINDS = (".pdf", ".docx", ".pptx", ".html", ".htm", ".txt", ".md")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
MAX_CHARS = 2_000_000


def _docx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))      # noqa: S314  (no external entities are resolved by ElementTree)
    lines = []
    for block in root.iter():
        if block.tag == _W + "p":
            cells = "".join(t.text or "" if t.tag == _W + "t" else "\t" if t.tag == _W + "tab" else "" for t in block.iter())
            if cells.strip():
                lines.append(cells.strip())
    return "\n".join(lines)


def _pptx(data: bytes) -> str:
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.search(r"\d+", n.rsplit("/", 1)[1]).group()))
        for name in slides:
            root = ElementTree.fromstring(z.read(name))                 # noqa: S314
            for para in root.iter(_A + "p"):
                text = "".join(t.text or "" for t in para.iter(_A + "t")).strip()
                if text:
                    out.append(text)
            out.append("")
    return "\n".join(out)


def _pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as err:
        raise ApiError(501, "missing", "Reading PDF files needs the pypdf package, which this copy of the app does not have.") from err
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ApiError(422, "locked", "That PDF is protected with a password.")
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except ApiError:
        raise
    except Exception as err:
        raise ApiError(422, "bad_file", f"That PDF could not be read: {str(err).splitlines()[0][:200]}") from err
    if len(text.strip()) < 20:
        raise ApiError(422, "no_text", "That PDF holds no text, only pictures of pages. It would need text recognition first.")
    return text


def _html(data: bytes) -> str:
    text = data.decode("utf-8-sig", "replace")
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = re.sub(r"(?i)<(br|/p|/div|/li|/h[1-6]|/tr)\b[^>]*>", "\n", text)
    return html.unescape(re.sub(r"<[^>]+>", " ", text))


def is_document(name: str) -> bool:
    return name.lower().endswith((".pdf", ".docx", ".pptx", ".html", ".htm"))


def text_of(name: str, data: bytes) -> str:
    """The text of a file, lines kept. Unknown kinds are read as plain text."""
    low = name.lower()
    try:
        if low.endswith(".pdf"):
            text = _pdf(data)
        elif low.endswith(".docx"):
            text = _docx(data)
        elif low.endswith(".pptx"):
            text = _pptx(data)
        elif low.endswith((".html", ".htm")):
            text = _html(data)
        else:
            text = data.decode("utf-8-sig", "replace")
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as err:
        raise ApiError(422, "bad_file", f"{name} could not be read as a {low.rsplit('.', 1)[-1]} file.") from err
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text[:MAX_CHARS]
