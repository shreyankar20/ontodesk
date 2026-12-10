"""A document as the app reads it: PDF, Word, PowerPoint, HTML or plain text.

A document is more than its words. A heading, a table, a phrase in bold, a list and the page something stands on
all say which words matter, so a file is read into blocks that keep them:

    {"kind": "heading" | "text" | "item" | "table", "text": "...", "level": 1.., "page": 3,
     "section": "3 Lending › 3.2 Renewals", "strong": ["phrases in bold or italics"], "rows": [[cell, ...], ...]}

Word and PowerPoint files are zip files of XML, read with what Python brings along. A PDF is read with
`pdfplumber`, which knows where each word stands and how large it is: that gives columns in their order, headings,
tables, and lets page headers and footers be left out. Nothing is sent anywhere: the file is read on this computer."""

from __future__ import annotations

import html
import io
import re
import statistics
import zipfile
from collections import Counter
from html.parser import HTMLParser
from xml.etree import ElementTree

from ontodesk.core import ocr
from ontodesk.core.store import ApiError

KINDS = (".pdf", ".docx", ".pptx", ".html", ".htm", ".txt", ".md")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
MAX_CHARS = 2_000_000
MAX_PAGES = 600
MAX_OCR_PAGES = 200            # scanned pages read per file: each takes a few seconds
MAX_PICTURES = 80              # pictures read per file
_PICTURE_KINDS = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp")
_BULLET = re.compile(r"^\s*(?:[•◦▪■●○‣·*–—-]|\(?\d{1,2}[.)]|\(?[a-z][.)])\s+")
_NUMBERED = re.compile(r"^\s*(?:\d{1,2}(?:\.\d{1,2}){0,4}\.?|[IVX]{1,4}\.|§\s*\d+[a-z]?)\s+\S")
_EDGE_NUMBER = re.compile(r"[-–—\s]*(?:page|seite)?\s*\d{1,4}(?:\s*(?:/|of|von)\s*\d{1,4})?[-–—\s]*")
_STRIP = " .,;:()\"“”„'"


def _tidy(text: str) -> str:
    return " ".join(text.replace("­", "").replace(" ", " ").split())


def _block(kind: str, text: str, **more) -> dict:
    return {"kind": kind, "text": _tidy(text), "level": None, "page": None, "section": "", "strong": [], **more}


def _looks_like_heading(text: str) -> bool:
    return 2 <= len(text) <= 90 and not text.rstrip().endswith((".", ";", ",", ":")) and len(text.split()) <= 12


# ---------------------------------------------------------------- pictures

class _Pictures:
    """The text of the pictures of one file. A picture is read once however often it is used, small ones (logos,
    icons) are passed over, and after a number of pictures the rest is left alone."""

    def __init__(self):
        self.seen: dict[int, list[dict]] = {}
        self.read = 0

    def blocks(self, data: bytes) -> list[dict]:
        key = hash(data)
        if key in self.seen:
            return []                                 # the same picture again (a logo on every slide): said once
        self.seen[key] = []
        if not ocr.available() or self.read >= MAX_PICTURES:
            return []
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(data))
            img.load()
        except Exception:                             # noqa: BLE001  (a picture format the library does not open: no text from it)
            return []
        if img.width < 160 or img.height < 60:
            return []
        self.read += 1
        try:
            found = _picture_layout(img)
        except Exception:                             # noqa: BLE001
            return []
        self.seen[key] = found
        return found


def _picture_layout(img, number: int | None = None) -> list[dict]:
    """The text of a picture as blocks, laid out as a scanned page is: columns in order, tables as tables."""
    words = ocr.words(img, 0.5)                       # half a point a pixel: a screenshot's letters come out near the size of print
    if sum(len(w["text"]) for w in words) < 12:
        return []
    lines = _in_order(words, img.width * 0.5)
    sizes = sorted(ln["size"] for ln in lines)
    out = _page_blocks(lines, [], sizes[len(sizes) // 2] if sizes else 10.0, [], number)
    for b in out:
        b["picture"] = True
        b.pop("scan", None)
        b["text"] = _tidy(b["text"])
    return out


def _rels(z: zipfile.ZipFile, part: str) -> dict[str, str]:
    """Relationship id -> the file inside the zip it points at, for one part (word/document.xml, a slide)."""
    folder, name = part.rsplit("/", 1)
    try:
        root = ElementTree.fromstring(z.read(f"{folder}/_rels/{name}.rels"))      # noqa: S314
    except KeyError:
        return {}
    out = {}
    for r in root.iter(_REL + "Relationship"):
        target = r.get("Target") or ""
        if r.get("TargetMode") == "External" or not target.lower().endswith(_PICTURE_KINDS):
            continue
        path = target.lstrip("/") if target.startswith("/") else f"{folder}/{target}"
        parts: list[str] = []
        for seg in path.split("/"):
            if seg == "..":
                parts and parts.pop()
            elif seg and seg != ".":
                parts.append(seg)
        out[r.get("Id") or ""] = "/".join(parts)
    return out


def _picture_blocks(el, z: zipfile.ZipFile, rels: dict, pics: _Pictures, **more) -> list[dict]:
    out = []
    for blip in el.iter(_A + "blip"):
        path = rels.get(blip.get(_R + "embed") or "")
        if not path:
            continue
        try:
            data = z.read(path)
        except KeyError:
            continue
        out += [{**b, **more} for b in pics.blocks(data)]
    return out


# ---------------------------------------------------------------- Word

def _on(el) -> bool:
    return el is not None and el.get(_W + "val", "true") not in ("0", "false", "none")


def _docx_styles(z: zipfile.ZipFile) -> dict[str, int]:
    """Style id -> heading level, read from the names and outline levels of the styles (also of a German Word)."""
    try:
        root = ElementTree.fromstring(z.read("word/styles.xml"))        # noqa: S314  (no external entities are resolved by ElementTree)
    except KeyError:
        return {}
    levels, based = {}, {}
    for st in root.iter(_W + "style"):
        sid = st.get(_W + "styleId") or ""
        name = (st.find(_W + "name").get(_W + "val") if st.find(_W + "name") is not None else sid) or sid
        m = re.search(r"(?:heading|überschrift|berschrift|titre)\s*(\d)", name.lower())
        out = st.find(f"{_W}pPr/{_W}outlineLvl")
        if m:
            levels[sid] = int(m.group(1))
        elif name.lower() in ("title", "titel"):
            levels[sid] = 1
        elif out is not None and (out.get(_W + "val") or "").isdigit() and int(out.get(_W + "val")) < 9:
            levels[sid] = int(out.get(_W + "val")) + 1
        if st.find(_W + "basedOn") is not None:
            based[sid] = st.find(_W + "basedOn").get(_W + "val")
    for sid, parent in based.items():                 # a style built on a heading style is a heading too
        if sid not in levels and parent in levels:
            levels[sid] = levels[parent]
    return levels


def _docx_para(p, styles: dict) -> dict | None:
    parts, strong, run_strong = [], [], []
    for r in p.iter(_W + "r"):
        rpr = r.find(_W + "rPr")
        emph = rpr is not None and (_on(rpr.find(_W + "b")) or _on(rpr.find(_W + "i")))
        text = "".join(t.text or "" if t.tag == _W + "t" else " " if t.tag in (_W + "tab", _W + "br", _W + "cr") else "" for t in r)
        if not text:
            continue
        parts.append(text)
        if emph:
            run_strong.append(text)
        elif run_strong:
            strong.append("".join(run_strong))
            run_strong = []
    if run_strong:
        strong.append("".join(run_strong))
    text = _tidy("".join(parts))
    if not text:
        return None
    ppr = p.find(_W + "pPr")
    style = ppr.find(_W + "pStyle").get(_W + "val") if ppr is not None and ppr.find(_W + "pStyle") is not None else None
    level = styles.get(style or "")
    if level is None and ppr is not None and ppr.find(_W + "outlineLvl") is not None and (ppr.find(_W + "outlineLvl").get(_W + "val") or "9").isdigit():
        lvl = int(ppr.find(_W + "outlineLvl").get(_W + "val"))
        level = lvl + 1 if lvl < 9 else None
    strong = [s for s in (_tidy(s) for s in strong) if s]
    whole = len(strong) == 1 and strong[0] == text
    if level is None and whole and _looks_like_heading(text):
        level = 6                                     # a short line all in bold: a heading in everything but its style
    if level is not None:
        return _block("heading", text, level=level)
    kind = "item" if ppr is not None and ppr.find(_W + "numPr") is not None else "text"
    return _block(kind, text, strong=[] if whole else [s.strip(_STRIP) for s in strong if 2 <= len(s.strip(_STRIP)) <= 80])


def _docx_body(parent, styles: dict, out: list, pictures=None) -> None:
    for el in parent:
        if el.tag == _W + "p":
            b = _docx_para(el, styles)
            if b:
                out.append(b)
            if pictures:
                out += pictures(el)                   # the text of a picture stands where the picture does
        elif el.tag == _W + "tbl":
            rows = []
            for tr in el.iter(_W + "tr"):
                cells = [_tidy(" ".join("".join(t.text or "" for t in p.iter(_W + "t")) for p in tc.iter(_W + "p"))) for tc in tr.findall(_W + "tc")]
                if any(cells):
                    rows.append(cells)
            if rows:
                out.append(_block("table", "", rows=rows))
        elif el.tag == _W + "sdt":                    # a content control: what it holds is ordinary content
            inner = el.find(_W + "sdtContent")
            if inner is not None:
                _docx_body(inner, styles, out, pictures)


def _docx(data: bytes) -> list[dict]:
    out: list[dict] = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        styles = _docx_styles(z)
        root = ElementTree.fromstring(z.read("word/document.xml"))      # noqa: S314
        body = root.find(_W + "body")
        rels, pics = _rels(z, "word/document.xml"), _Pictures()
        _docx_body(body if body is not None else root, styles, out, (lambda el: _picture_blocks(el, z, rels, pics)) if rels else None)
        if "word/footnotes.xml" in z.namelist():
            notes = ElementTree.fromstring(z.read("word/footnotes.xml"))  # noqa: S314
            found = [b for b in (_docx_para(p, {}) for p in notes.iter(_W + "p")) if b and len(b["text"]) > 3]
            if found:
                out.append(_block("heading", "Footnotes", level=1))
                out += [{**b, "kind": "text"} for b in found]
    return out


# ---------------------------------------------------------------- PowerPoint

def _all_rels(z: zipfile.ZipFile, part: str) -> list[tuple[str, str, str]]:
    """Every relationship of one part: (id, kind, the file inside the zip it points at). The kind is the last word of its type."""
    folder, name = part.rsplit("/", 1)
    try:
        root = ElementTree.fromstring(z.read(f"{folder}/_rels/{name}.rels"))      # noqa: S314
    except KeyError:
        return []
    out = []
    for r in root.iter(_REL + "Relationship"):
        target = r.get("Target") or ""
        if r.get("TargetMode") == "External" or not target:
            continue
        path = target.lstrip("/") if target.startswith("/") else f"{folder}/{target}"
        parts: list[str] = []
        for seg in path.split("/"):
            if seg == "..":
                parts and parts.pop()
            elif seg and seg != ".":
                parts.append(seg)
        out.append((r.get("Id") or "", (r.get("Type") or "").rsplit("/", 1)[-1], "/".join(parts)))
    return out


_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_FURNITURE = ("ftr", "dt", "sldNum", "hdr")           # the footer, the date and the slide number: on every slide, and no part of what it says


def _texts(root) -> list[str]:
    """The paragraphs of a piece of drawing XML, as text."""
    out = []
    for para in root.iter(_A + "p"):
        text = _tidy("".join(t.text or "" for t in para.iter(_A + "t")))
        if text:
            out.append(text)
    return out


def _pptx(data: bytes) -> list[dict]:
    """A presentation, slide by slide: the title as a heading, then what stands on the slide from top to bottom and
    left to right (text, tables, diagrams, charts, pictures), then the speaker's notes. Footers, dates and slide
    numbers are left out. A hidden slide is read, and says that it is hidden."""
    out: list[dict] = []
    pics = _Pictures()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.search(r"\d+", n.rsplit("/", 1)[1]).group()))
        for number, name in enumerate(slides, 1):
            root = ElementTree.fromstring(z.read(name))                 # noqa: S314
            links = _all_rels(z, name)
            rels = {i: path for i, kind, path in links if path.lower().endswith(_PICTURE_KINDS)}
            by_id = {i: path for i, _, path in links}
            more = {"page": number, **({"hidden": True} if root.get("show") in ("0", "false") else {})}
            tree = root.find(f"{_P}cSld/{_P}spTree")
            pieces: list[tuple[tuple, list[dict]]] = []      # (where it stands, its blocks)

            def place(el, order: int) -> tuple:
                off = el.find(f".//{_A}xfrm/{_A}off")
                if off is None or not (off.get("y") or "").lstrip("-").isdigit():
                    return (0, 0, 0, order)           # a box that takes its place from the layout: the main text, right after the title
                return (1, int(off.get("y")) // 457200, int(off.get("x") or 0), order)      # rows of half an inch, then left to right

            def text_blocks(sp) -> list[dict]:
                ph = sp.find(f"{_P}nvSpPr/{_P}nvPr/{_P}ph")
                kind = ph.get("type") if ph is not None else None
                if kind in _FURNITURE:
                    return []
                found = []
                for para in sp.iter(_A + "p"):
                    runs = [(("".join(t.text or "" for t in r.iter(_A + "t"))), r.find(_A + "rPr")) for r in para.iter(_A + "r")]
                    text = _tidy("".join(t for t, _ in runs))
                    if not text:
                        continue
                    if kind in ("title", "ctrTitle"):
                        found.append(_block("heading", text, level=1, **more))
                    else:
                        strong = [_tidy(t) for t, pr in runs if pr is not None and (pr.get("b") == "1" or pr.get("i") == "1") and t.strip()]
                        found.append(_block("item", text, strong=[s for s in strong if s != text and 2 <= len(s) <= 80], **more))
                return found

            for order, el in enumerate(list(tree) if tree is not None else []):
                blocks: list[dict] = []
                if el.tag == _P + "sp":
                    blocks = text_blocks(el)
                elif el.tag == _P + "grpSp":          # a group: its boxes in the order they are in, where the group stands
                    for sp in el.iter(_P + "sp"):
                        blocks += text_blocks(sp)
                    for pic in el.iter(_P + "pic"):
                        blocks += _picture_blocks(pic, z, rels, pics, **more)
                elif el.tag == _P + "pic":
                    blocks = _picture_blocks(el, z, rels, pics, **more)
                elif el.tag == _P + "graphicFrame":
                    for tbl in el.iter(_A + "tbl"):
                        rows = [[_tidy("".join(t.text or "" for t in tc.iter(_A + "t"))) for tc in tr.findall(_A + "tc")] for tr in tbl.findall(_A + "tr")]
                        rows = [r for r in rows if any(r)]
                        if rows:
                            blocks.append(_block("table", "", rows=rows, **more))
                    # a diagram (SmartArt) keeps its words in a part of its own; a chart its title, series and categories
                    for node in el.iter():
                        for attr, value in node.attrib.items():
                            path = by_id.get(value) if attr.startswith(_R) else None
                            if not path:
                                continue
                            try:
                                part = ElementTree.fromstring(z.read(path))      # noqa: S314
                            except (KeyError, ElementTree.ParseError):
                                continue
                            if "/diagrams/data" in path:
                                blocks += [_block("item", text, diagram=True, **more) for text in dict.fromkeys(_texts(part))]
                            elif "/charts/" in path:
                                words = _texts(part) + [_tidy(v.text or "") for tag in ("tx", "cat") for holder in part.iter(_C + tag) for v in holder.iter(_C + "v")]
                                blocks += [_block("item", text, diagram=True, **more) for text in dict.fromkeys(w for w in words if w and not re.fullmatch(r"[\d\s.,%:/\-]+", w))]
                if blocks:
                    title = any(b["kind"] == "heading" for b in blocks)
                    pieces.append(((-1, 0, 0, order) if title else place(el, order), blocks))
            for _, blocks in sorted(pieces, key=lambda x: x[0]):
                out += blocks
            notes = next((path for _, kind, path in links if kind == "notesSlide"), None)
            if notes:
                try:
                    part = ElementTree.fromstring(z.read(notes))        # noqa: S314
                except (KeyError, ElementTree.ParseError):
                    part = None
                for sp in part.iter(_P + "sp") if part is not None else []:
                    ph = sp.find(f"{_P}nvSpPr/{_P}nvPr/{_P}ph")
                    if ph is not None and ph.get("type") == "body":      # the notes themselves; the picture of the slide and its number are other boxes
                        out += [_block("text", text, notes=True, **more) for text in _texts(sp)]
    return out


# ---------------------------------------------------------------- PDF

def _pdf_flat(data: bytes) -> list[dict]:
    """The plain way, when the layout cannot be read: the text of each page, a block per paragraph."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ApiError(422, "locked", "That PDF is protected with a password.")
        pages = [(page.extract_text() or "") for page in reader.pages]
    except ApiError:
        raise
    except Exception as err:
        raise ApiError(422, "bad_file", f"That PDF could not be read: {str(err).splitlines()[0][:200]}") from err
    if len("".join(pages).strip()) < 20:
        raise ApiError(422, "no_text", "That PDF holds no text, only pictures of pages. It would need text recognition first.")
    return [_block("text", part, page=n) for n, text in enumerate(pages, 1) for part in re.split(r"\n\s*\n", text) if part.strip()]


def _emph(w: dict) -> bool:
    font = (w.get("fontname") or "").lower()
    return any(k in font for k in ("bold", "black", "semibold", "italic", "oblique", "heavy"))


def _cells(ws: list[dict]) -> list[dict]:
    """The words of one line in groups that a wide gap keeps apart: the cells of a table row without ruling lines."""
    groups = [[ws[0]]]
    for a, b in zip(ws, ws[1:]):
        if b["x0"] - a["x1"] > max(14.0, 1.8 * (b.get("size") or 10)):
            groups.append([b])
        else:
            groups[-1].append(b)
    return [{"x0": g[0]["x0"], "x1": g[-1]["x1"], "text": " ".join(w["text"] for w in g)} for g in groups]


def _rows(words: list[dict]) -> list[list[dict]]:
    """Words that stand on one line, the lines top to bottom."""
    rows: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["top"], 1), w["x0"])):
        if rows and abs(rows[-1][0]["top"] - w["top"]) <= max(2.5, 0.35 * (w.get("size") or 10)):
            rows[-1].append(w)
        else:
            rows.append([w])
    for ws in rows:
        ws.sort(key=lambda w: w["x0"])
    return rows


def _lines(words: list[dict]) -> list[dict]:
    """The lines of some words, each with its text, place, size, what is set in bold, and its cells."""
    lines = []
    for ws in _rows(words):
        bold = [_emph(w) for w in ws]
        strong, cur = [], []
        for w, b in zip(ws, bold):
            if b:
                cur.append(w["text"])
            elif cur:
                strong.append(" ".join(cur))
                cur = []
        if cur:
            strong.append(" ".join(cur))
        lines.append({"text": " ".join(w["text"] for w in ws), "top": min(w["top"] for w in ws), "bottom": max(w["bottom"] for w in ws), "x0": ws[0]["x0"], "x1": ws[-1]["x1"],
                      "size": statistics.median(w.get("size") or 10 for w in ws), "bold": all(bold), "strong": strong, "cells": _cells(ws), "ocr": any(w.get("ocr") for w in ws)})
    return lines


def _gutters(words: list[dict], width: float) -> list[float]:
    """The x of every empty strip that parts columns of running text, left to right. None for a page in one column,
    and none where the strips part the cells of a table: a table is read by its rows, not column by column."""
    if len(words) < (12 if any(w.get("ocr") for w in words) else 60):
        return []
    step = 3.0
    bins: Counter = Counter()
    for w in words:
        for b in range(int(w["x0"] // step), int(w["x1"] // step) + 1):
            bins[b] += 1
    lines = max(1, len({round(w["top"] / 4) for w in words}))
    runs: list[list[int]] = []
    run: list[int] = []
    for b in range(int(width * 0.1 // step), int(width * 0.9 // step) + 2):
        if bins[b] <= lines * 0.04 and b <= int(width * 0.9 // step):
            run.append(b)
        else:
            if len(run) * step >= 9:
                runs.append(run)
            run = []
    xs = [(r[0] + r[-1] + 1) * step / 2 for r in runs]

    def columns(xs: list[float]) -> list[list[dict]]:
        edges = [float("-inf"), *xs, float("inf")]
        return [[w for w in words if edges[i] <= (w["x0"] + w["x1"]) / 2 < edges[i + 1]] for i in range(len(edges) - 1)]
    while xs:                                         # a strip with next to nothing on one side is a margin, not a gutter
        parts = columns(xs)
        thin = next((i for i, part in enumerate(parts) if len(part) < len(words) * 0.12), None)
        if thin is None:
            break
        xs.pop(min(thin, len(xs) - 1))
    if not xs:
        return []
    edges = [min(w["x0"] for w in words), *xs, max(w["x1"] for w in words)]
    for i, part in enumerate(columns(xs)):            # running text fills its column; the cells of a table do not
        mine = _lines(part)
        if len(mine) >= 3 and statistics.median((ln["x1"] - ln["x0"]) / max(1.0, edges[i + 1] - edges[i]) for ln in mine) < 0.45:
            return []
    return xs


def _in_order(words: list[dict], width: float) -> list[dict]:
    """The lines of a page as they are read: a column down, then the next; a line across the columns stays where it is."""
    xs = _gutters(words, width)
    if not xs:
        return _lines(words)
    edges = [float("-inf"), *xs, float("inf")]
    out: list[dict] = []
    cols: list[list[dict]] = [[] for _ in range(len(xs) + 1)]

    def flush():
        for col in cols:
            out.extend(_lines(col))
            col.clear()
    for ws in _rows(words):
        if any(w["x0"] < x < w["x1"] for w in ws for x in xs):      # a word stands on a strip: this line runs across the page
            flush()
            out.extend(_lines(ws))
        else:
            for w in ws:
                mid = (w["x0"] + w["x1"]) / 2
                cols[next(i for i in range(len(cols)) if edges[i] <= mid < edges[i + 1])].append(w)
    flush()
    return out


def _borderless(lines: list[dict]) -> list:
    """The lines of a page with the tables that have no ruling lines taken out: rows whose cells start at the same
    places, three rows or more. A line that only fills a later column carries on the cell above it. Returns the
    lines as they are, and for each such table `{"rows": [...], "top": y}` where it stands."""
    out: list = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if len(ln["cells"]) < 2:
            out.append(ln)
            i += 1
            continue
        starts = [c["x0"] for c in ln["cells"]]
        col = lambda x: next((k for k, s in enumerate(starts) if abs(s - x) <= 8), None)      # noqa: E731
        rows = [[c["text"] for c in ln["cells"]]]
        began = [i]                                   # the line each row starts on
        last, j = ln, i + 1
        while j < len(lines):
            nx = lines[j]
            if nx["top"] - last["bottom"] > max(nx["size"], last["size"]) * 2.2:
                break
            ks = [col(c["x0"]) for c in nx["cells"]]
            if None in ks or len(set(ks)) != len(ks):
                break
            if 0 not in ks:                           # nothing in the first column: the cells above run on
                for k, c in zip(ks, nx["cells"]):
                    rows[-1][k] = (rows[-1][k] + " " + c["text"]).strip()
            elif len(ks) == 1 and nx["x1"] > starts[1] - 6:
                break                                 # one piece that runs past the first column: ordinary text again
            else:
                row = [""] * len(starts)
                for k, c in zip(ks, nx["cells"]):
                    row[k] = c["text"]
                rows.append(row)
                began.append(j)
            last, j = nx, j + 1
        while len(rows) > 1 and not any(rows[-1][1:]):        # a last row with only its first cell is the line after the table (a heading, a sentence)
            rows.pop()
            j = began.pop()
        if len(rows) >= 3 and sum(1 for r in rows if r[0] and r[1]) >= 3:
            out.append({"rows": rows, "top": ln["top"]})
            i = j
        else:
            out.append(ln)
            i += 1
    return out


def _page_blocks(lines: list[dict], inserts: list, body: float, larger: list, number: int | None) -> list[dict]:
    """The lines of one page (or of one picture) as blocks: headings, paragraphs, list items and tables, with the
    tables and pictures found beforehand put where they stand."""
    out: list[dict] = []
    p = {"n": number, "lines": lines, "inserts": inserts}
    para: dict | None = None
    last = None
    inserts = sorted(p["inserts"], key=lambda t: t[0])
    for item in _borderless(p["lines"]):
        top = item["top"]
        while inserts and inserts[0][0] <= top:
            para = None
            out.append(inserts.pop(0)[1])
        if "rows" in item:                        # a table without ruling lines
            para, last = None, None
            out.append(_block("table", "", rows=item["rows"], page=p["n"]))
            continue
        ln = item
        text = ln["text"].strip()
        if not text:
            continue
        size = round(ln["size"] * 2) / 2
        big = size >= body * (1.3 if ln["ocr"] else 1.12)
        heading = (big and len(text) <= 140) or (ln["bold"] and _looks_like_heading(text)) or (bool(_NUMBERED.match(text)) and ln["bold"] and len(text) <= 120) \
            or (ln["ocr"] and bool(_NUMBERED.match(text)) and _looks_like_heading(text) and len(text.split()) <= 8)
        if heading:
            level = (larger.index(size) + 1 if size in larger else len(larger) + 1) if not ln["ocr"] else (1 if size >= body * 1.5 else 2)
            prev = out[-1] if out else None
            if prev and prev["kind"] == "heading" and prev["page"] == p["n"] and prev["level"] == level and last is not None and ln["top"] - last["bottom"] < size * 0.9:
                prev["text"] = _tidy(prev["text"] + " " + text)      # a heading that runs over two lines
            else:
                out.append(_block("heading", text, level=level, page=p["n"], scan=ln["ocr"]))
            para, last = None, ln
            continue
        bullet = bool(_BULLET.match(text))
        gap = ln["top"] - last["bottom"] if last is not None else 99
        if para is not None and not bullet and -size * 2 < gap < size * 0.85:
            if para["text"].endswith("-") and text[:1].islower():
                para["text"] = para["text"][:-1] + text              # a word divided at the end of a line
            else:
                para["text"] = para["text"] + " " + text
            if not ln["bold"]:
                para["strong"] += ln["strong"]
        else:
            para = _block("item" if bullet else "text", _BULLET.sub("", text) if bullet else text, page=p["n"], strong=[] if ln["bold"] else list(ln["strong"]), scan=ln["ocr"])
            out.append(para)
        last = ln
    out += [block for _, block in inserts]
    return out


def _pdf(data: bytes, progress=None) -> list[dict]:
    try:
        import pdfplumber
    except ImportError:
        return _pdf_flat(data)
    pages = []
    can_read = ocr.available()
    scans = pictures = 0
    drawn = None                                      # the same file opened for drawing pages, only when a page must be read as a picture

    def picture_of(number: int):
        nonlocal drawn
        import pypdfium2
        if drawn is None:
            drawn = pypdfium2.PdfDocument(data)
        return drawn[number - 1].render(scale=ocr.DPI / 72).to_pil()
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for number, page in enumerate(pdf.pages[:MAX_PAGES], 1):
                inserts: list[tuple[float, dict]] = []        # tables and pictures, each with where it stands on the page
                boxes = []
                try:
                    for t in page.find_tables():
                        rows = [[_tidy(c or "") for c in row] for row in t.extract()]
                        rows = [r for r in rows if any(r)]
                        if rows and max(len(r) for r in rows) >= 2:
                            boxes.append(t.bbox)
                            inserts.append((t.bbox[1], _block("table", "", rows=rows, page=number)))
                except Exception:                     # noqa: BLE001  (a page whose lines confuse the table finder is still read as text)
                    boxes = []
                words = page.extract_words(extra_attrs=["size", "fontname"], use_text_flow=False, keep_blank_chars=False)
                words = [w for w in words if not any(b[0] - 1 <= w["x0"] and w["x1"] <= b[2] + 1 and b[1] - 1 <= w["top"] and w["bottom"] <= b[3] + 1 for b in boxes)]
                images = [im for im in (page.images or []) if im.get("width", 0) >= 110 and im.get("height", 0) >= 45]
                scan = can_read and len(words) < 5 and not inserts and scans < MAX_OCR_PAGES
                if scan:
                    scans += 1                        # a page without text of its own: read as a picture, after the loop, several at once
                elif can_read and images and pictures < MAX_PICTURES:
                    img = None
                    for im in images:
                        x0, top, x1, bottom = im["x0"], im["top"], im["x1"], im["bottom"]
                        if (x1 - x0) * (bottom - top) > 0.9 * float(page.width) * float(page.height):
                            continue                  # a picture behind the whole page: a background
                        if any(x0 <= w["x0"] and w["x1"] <= x1 and top <= w["top"] and w["bottom"] <= bottom for w in words):
                            continue                  # the text over it is in the page already
                        try:
                            img = img or picture_of(number)
                            s = ocr.DPI / 72
                            found = _picture_layout(img.crop((int(x0 * s), int(top * s), int(x1 * s), int(bottom * s))), number)
                        except Exception:             # noqa: BLE001
                            continue
                        pictures += 1
                        inserts += [(top + n * 0.01, b) for n, b in enumerate(found)]
                pages.append({"n": number, "height": float(page.height), "width": float(page.width), "words": words, "scan": scan, "inserts": inserts})
        # scanned pages: drawn one after the other (drawing is not safe side by side), read several at once. The words keep their places.
        waiting = [pg for pg in pages if pg["scan"]]
        if waiting:
            from concurrent.futures import ThreadPoolExecutor
            side = ocr.side_by_side()
            read_one = lambda img: ocr.words(img, 72 / ocr.DPI)      # noqa: E731
            with ThreadPoolExecutor(side) as pool:
                for i in range(0, len(waiting), side):
                    group = waiting[i:i + side]
                    try:
                        images = [picture_of(pg["n"]) for pg in group]
                        for pg, found in zip(group, pool.map(read_one, images)):
                            pg["words"] = found
                    except Exception:                 # noqa: BLE001  (pages that cannot be drawn or read stay empty)
                        pass
                    if progress:
                        progress(min(len(waiting), i + side), len(waiting))
        for pg in pages:
            pg["lines"] = _in_order(pg.pop("words"), pg["width"])
    except Exception as err:
        said = f"{type(err).__name__} {err}".lower()
        if "password" in said or "encrypt" in said:
            raise ApiError(422, "locked", "That PDF is protected with a password.") from err
        return _pdf_flat(data)
    finally:
        if drawn is not None:
            drawn.close()
    if sum(len(p["lines"]) for p in pages) == 0 and not any(p["inserts"] for p in pages):
        raise ApiError(422, "no_text", "That PDF holds only pictures of pages, and no text could be read in them." if can_read
                       else "That PDF holds no text, only pictures of pages. Reading them needs the text recognition part, which this copy of the app does not have.")
    # what stands at the top or bottom of most pages (a running title, a page number) is not part of the text
    edge: Counter = Counter()
    norm = lambda s: re.sub(r"\d+", "#", s.lower())                      # noqa: E731
    at_edge = lambda ln, p: ln["top"] < p["height"] * 0.09 or ln["bottom"] > p["height"] * 0.92        # noqa: E731
    for p in pages:
        for ln in p["lines"]:
            if at_edge(ln, p):
                edge[norm(ln["text"])] += 1
    repeated = {k for k, n in edge.items() if (len(pages) >= 3 and n >= len(pages) * 0.5) or (len(pages) == 2 and n == 2)}
    sizes: Counter = Counter()
    for p in pages:
        p["lines"] = [ln for ln in p["lines"] if not (at_edge(ln, p) and (norm(ln["text"]) in repeated or _EDGE_NUMBER.fullmatch(ln["text"].lower())))]
        for ln in p["lines"]:
            sizes[round(ln["size"] * 2) / 2] += len(ln["text"])
    body = sizes.most_common(1)[0][0] if sizes else 10.0
    # a scan gives sizes by the height of each line, which wavers: only a clearly larger line is a heading there
    larger = sorted({s for s in sizes if s >= body * 1.12}, reverse=True)
    out: list[dict] = []
    for p in pages:
        out += _page_blocks(p["lines"], p["inserts"], body, larger, p["n"])
    for b in out:
        b["text"] = _tidy(b["text"])
        b["strong"] = [s for s in dict.fromkeys(x.strip(_STRIP) for x in b["strong"]) if 2 <= len(s) <= 80]
    return out


# ---------------------------------------------------------------- HTML and plain text

_VOID = {"br", "img", "hr", "input", "meta", "link", "area", "base", "col", "embed", "source", "track", "wbr"}
# what belongs to the page and not to its text: navigation, side boxes, footers, lists of references, edit links
_PAGE_FURNITURE = re.compile(r"(?:^|[\s_-])(?:nav|navbar|navbox|navigation|menu|sidebar|footer|breadcrumbs?|toc|reflist|references?|citations?|footnotes?|noprint|metadata|catlinks|editsection|hatnote|cookie|banner)(?:$|[\s_-])", re.I)
_OPENS = re.compile(r"^\s*(?:\(?(?:\d{1,3}|[a-z]{1,2}|[ivxlc]{1,5})[.)]\s*)?$", re.I)      # nothing yet in the paragraph, or only its number
_CITE_MARK = re.compile(r"^\s*\[[^\]]{1,20}\]\s*$")      # "[12]", "[a]", "[citation needed]": a raised mark in square brackets


class _Html(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[dict] = []
        self.buf: list[str] = []
        self.strong: list[str] = []
        self.kind, self.level, self.skip, self.emph = "text", None, 0, 0
        self.rows: list[list[str]] | None = None
        self.row: list[str] | None = None
        self.open: list[tuple] = []                  # the tags that are open, and whether each is left out
        self.sup: list[str] | None = None            # the text of a raised mark, kept back until it is known what it is

    def flush(self):
        text = _tidy("".join(self.buf))
        if text and self.rows is None:
            self.out.append(_block(self.kind, text, level=self.level, strong=[s for s in (_tidy(x) for x in self.strong) if s and s != text and len(s) <= 80]))
        self.buf, self.strong, self.kind, self.level = [], [], "text", None

    def handle_starttag(self, tag, attrs):
        if tag not in _VOID:
            a = dict(attrs)
            out = tag in ("script", "style", "nav", "footer", "aside", "noscript", "svg", "form", "button", "select", "template") \
                or a.get("role") in ("navigation", "banner", "contentinfo", "note", "search") or bool(_PAGE_FURNITURE.search(" ".join(filter(None, (a.get("class"), a.get("id"))))))
            self.open.append((tag, out))
            self.skip += out
        if self.skip:
            return
        if tag == "sup":
            self.sup = []
        elif re.fullmatch(r"h[1-6]", tag):
            self.flush()
            self.kind, self.level = "heading", int(tag[1])
        elif tag in ("p", "div", "li", "br", "section", "article", "dt", "dd"):
            self.flush()
            self.kind = "item" if tag == "li" else "text"
        elif tag in ("b", "strong") or (tag in ("em", "i", "dfn") and _OPENS.match("".join(self.buf))):
            # bold sets a name apart. Italics are for titles and stress and say nothing, except where they open a
            # paragraph or a list entry: that is how a term is set before its meaning ("(a) Acquirer means …").
            self.emph += 1
            self.strong.append("")
            self.open[-1] = (tag, False, True) if tag not in ("b", "strong") else self.open[-1]
        elif tag == "table":
            self.flush()
            self.rows = []
        elif tag == "tr" and self.rows is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.buf = []

    def handle_endtag(self, tag):
        was_out = counted = False
        while self.open:                             # close what was left open inside it as well
            t, out, *italic = self.open.pop()
            self.skip -= out
            was_out = was_out or out
            if t == tag:
                counted = bool(italic)                # italics that were taken as setting a name apart
                break
        if was_out or self.skip:
            return
        if tag == "sup" and self.sup is not None:
            text, self.sup = "".join(self.sup), None
            if not _CITE_MARK.match(text):           # "[12]" after a sentence is a pointer to a note, not part of the text
                self.handle_data(text)
        elif tag in ("b", "strong") or counted:
            self.emph = max(0, self.emph - 1)
        elif tag in ("td", "th") and self.row is not None:
            self.row.append(_tidy("".join(self.buf)))
            self.buf = []
        elif tag == "tr" and self.rows is not None and self.row is not None:
            if any(self.row):
                self.rows.append(self.row)
            self.row = None
        elif tag == "table" and self.rows is not None:
            if self.rows:
                self.out.append(_block("table", "", rows=self.rows))
            self.rows, self.buf = None, []
        elif re.fullmatch(r"h[1-6]", tag) or tag in ("p", "div", "li", "dt", "dd"):
            self.flush()

    def handle_data(self, data):
        if self.skip:
            return
        if self.sup is not None:
            self.sup.append(data)
            return
        self.buf.append(data)
        if self.emph and self.strong:
            self.strong[-1] += data


def _html(data: bytes) -> list[dict]:
    parser = _Html()
    parser.feed(data.decode("utf-8-sig", "replace"))
    parser.flush()
    return parser.out


_MD_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")


def _plain(text: str) -> list[dict]:
    out: list[dict] = []
    para: list[str] = []

    def flush():
        if para:
            joined = " ".join(para)
            out.append(_block("text", _MD_BOLD.sub(lambda m: m.group(1) or m.group(2), joined), strong=[a or b for a, b in _MD_BOLD.findall(joined)]))
            para.clear()
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if not s:
            flush()
        elif m:
            flush()
            out.append(_block("heading", m.group(2).strip("# "), level=len(m.group(1))))
        elif _BULLET.match(line):
            flush()
            out.append(_block("item", _BULLET.sub("", line)))
        elif s.isupper() and _looks_like_heading(s) and len(s) > 3 and not para:
            out.append(_block("heading", s, level=2))
        elif re.match(r"^[^:–—=]{2,70}(?::|\s[–—-]\s|\s=\s)\s*\S", s):
            flush()                                   # "Term: meaning" on a line of its own stays a block of its own
            out.append(_block("text", s))
        else:
            para.append(s)
    flush()
    return out


# ---------------------------------------------------------------- the whole

def is_document(name: str) -> bool:
    return name.lower().endswith((".pdf", ".docx", ".pptx", ".html", ".htm"))


_MARKER = re.compile(r"^\(?(?:\d{1,3}|[a-z]{1,2}|[ivxlc]{1,5})[.)]$|^[-•–·*]$", re.I)


# ---------------------------------------------------------------- Markdown

_MD_FENCE = re.compile(r"^\s{0,3}(```|~~~)")
_MD_RULE = re.compile(r"^\s{0,3}([-*_])(?:\s*\1){2,}\s*$")
_MD_REF = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*\S")                 # "[1]: https://…" and "[^1]: a note": where links and notes point to
_MD_ITEM = re.compile(r"^(\s*)(?:[-*+•]|\d{1,3}[.)])\s+(?:\[[ xX]\]\s+)?")
_MD_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_MD_IMAGE = re.compile(r"!\[[^\]]*\](?:\((?:[^()]|\([^()]*\))*\)|\[[^\]]*\])")
_MD_NOTE = re.compile(r"\[\^[^\]]+\]")
_MD_LINK = re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\((?:[^()]|\([^()]*\))*\)")
_MD_REFLINK = re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*\])+)\]\[[^\]]*\]")
_MD_SUP = re.compile(r"<sup\b[^>]*>(.*?)</sup>", re.I | re.S)
_MD_TAG = re.compile(r"</?[a-zA-Z][^<>]*>|<https?://[^<>\s]+>|<!--.*?-->", re.S)
_MD_CODE = re.compile(r"`+([^`]+?)`+")
_MD_ITALIC = re.compile(r"(?<![*\w\\])\*(?![\s*])([^*\n]+?)(?<![\s\\])\*(?![*\w])|(?<![_\w\\])_(?![\s_])([^_\n]+?)(?<![\s\\])_(?![_\w])")
_MD_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|>~])")


def _md_inline(text: str) -> tuple[str, list[str]]:
    """A line of Markdown as the words a reader sees, and the names it sets apart. A link is its text, not its
    address; a picture, a pointer to a note and a raised mark such as "[12]" are no text at all."""
    def link(m: re.Match) -> str:
        inner = m.group(1)
        return "" if _CITE_MARK.match(inner) else inner
    text = _MD_IMAGE.sub("", text)
    text = _MD_NOTE.sub("", text)
    text = _MD_SUP.sub(lambda m: "" if _CITE_MARK.match(_MD_TAG.sub("", _MD_LINK.sub(lambda k: k.group(1), m.group(1)))) else m.group(1), text)
    for _ in range(3):                               # a link inside a link's text
        text, n = _MD_LINK.subn(link, text)
        text, k = _MD_REFLINK.subn(link, text)
        if not n and not k:
            break
    text = _MD_TAG.sub("", text)
    # words set as code are read when they are words ("`due date`"); a call, a path or a file name is left out
    text = _MD_CODE.sub(lambda m: m.group(1) if re.fullmatch(r"[^\W\d_][^\W\d_ \-]*(?: [^\W\d_][^\W\d_\-]*){0,4}", m.group(1).strip()) else " ", text)
    strong = [a or b for a, b in _MD_BOLD.findall(text)]
    text = _MD_BOLD.sub(lambda m: m.group(1) or m.group(2), text)

    def italic(m: re.Match) -> str:
        inner = m.group(1) or m.group(2)
        # italics are for titles and stress and say nothing, except where they open the paragraph or entry: that is
        # how a term is set before its meaning (the same rule as for a web page)
        if _OPENS.match(text[:m.start()]):
            strong.append(inner)
        return inner
    text = _MD_ITALIC.sub(italic, text)
    text = _MD_ESCAPE.sub(lambda m: m.group(1), text)
    return html.unescape(text), [_tidy(html.unescape(_MD_ESCAPE.sub(lambda m: m.group(1), x))) for x in strong if x.strip()]


def _md_cells(line: str) -> list[str]:
    row = line.strip()
    row = row[1:] if row.startswith("|") else row
    row = row[:-1] if row.endswith("|") and not row.endswith("\\|") else row
    return [_tidy(_md_inline(c.replace("\\|", "|"))[0]) for c in re.split(r"(?<!\\)\|", row)]


def _markdown(text: str) -> list[dict]:
    """A Markdown file as blocks: headings (with # or underlined), paragraphs, list entries with the lines that
    continue them, and tables. Code set apart in a block, the settings at the top of the file and the lines that say
    where links point are not read."""
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":           # settings at the top ("front matter")
        end = next((i for i in range(1, min(len(lines), 80)) if lines[i].strip() in ("---", "...")), None)
        if end:
            lines = lines[end + 1:]
    out: list[dict] = []
    para: list[str] = []
    item: list[str] | None = None

    def emit(kind: str, raw: str, **more) -> None:
        shown, strong = _md_inline(raw)
        if shown.strip():
            out.append(_block(kind, shown, strong=strong, **more))

    def flush() -> None:
        nonlocal item
        if item is not None:
            emit("item", " ".join(item))
            item = None
        if para:
            emit("text", " ".join(para))
            para.clear()
    i, fence = 0, None
    while i < len(lines):
        line = lines[i]
        i += 1
        m = _MD_FENCE.match(line)
        if fence:
            if m and m.group(1) == fence:
                fence = None
            continue
        if m:
            flush()
            fence = m.group(1)
            continue
        line = re.sub(r"^\s{0,3}(?:>\s?)+", "", line)        # a quotation is read as what it says
        s = line.strip()
        if not s:
            flush()
            continue
        if _MD_REF.match(line):
            continue
        if re.fullmatch(r"=+|-+", s) and len(s) >= 2 and len(para) == 1 and item is None and _looks_like_heading(_md_inline(para[0])[0]):
            title = para.pop()                        # a line underlined with === or --- is a heading
            flush()
            emit("heading", title, level=1 if s[0] == "=" else 2)
            continue
        if _MD_RULE.match(line):
            flush()
            continue
        head = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", s)
        if head:
            flush()
            emit("heading", head.group(2), level=len(head.group(1)))
            continue
        if "|" in s and i < len(lines) and _MD_TABLE_RULE.match(lines[i]) and "-" in lines[i] and "|" in lines[i]:
            flush()
            rows = [_md_cells(s)]
            i += 1
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_md_cells(lines[i]))
                i += 1
            rows = [r for r in rows if any(r)]
            if rows:
                out.append(_block("table", "", rows=rows))
            continue
        entry = _MD_ITEM.match(line)
        if entry:
            flush()
            item = [line[entry.end():].strip()]
            continue
        if item is not None and line[:1] in (" ", "\t"):
            item.append(s)                            # an indented line goes on with the entry above it
            continue
        if item is not None:
            flush()
        if re.match(r"^[^:–—=]{2,70}(?::|\s[–—-]\s|\s=\s)\s*\S", _md_inline(s)[0]) and not para:
            emit("text", s)                           # "Term: meaning" on a line of its own stays a block of its own
            continue
        para.append(s)
    flush()
    return out


def _lists_from_tables(blocks: list[dict]) -> list[dict]:
    """A numbered list set with a hanging indent looks like a table of two columns, the numbers and the text. It is a
    list: each row becomes an item, without its number."""
    out = []
    for b in blocks:
        rows = b.get("rows") or []
        if b["kind"] == "table" and len(rows) >= 2 and all(len(r) >= 2 and _MARKER.match((r[0] or "").strip()) for r in rows):
            for r in rows:
                text = " ".join(c.strip() for c in r[1:] if c and c.strip())
                if text:
                    out.append({**{k: v for k, v in b.items() if k not in ("rows", "category")}, "kind": "item", "text": text})
        else:
            out.append(b)
    return out


def blocks_of(name: str, data: bytes, progress=None) -> list[dict]:
    """The blocks of a file, in reading order, each with the section it stands in. Unknown kinds are read as plain text.
    `progress(done, total)` is called as the scanned pages of a PDF are read."""
    low = name.lower()
    try:
        if low.endswith((".csv", ".tsv", ".xlsx", ".xlsm")):
            from ontodesk.core import sheets       # a spreadsheet becomes the same kind of blocks
            out = sheets.blocks_of(name, data)
        elif low.endswith(".pdf"):
            out = _pdf(data, progress)
        elif low.endswith(".docx"):
            out = _docx(data)
        elif low.endswith(".pptx"):
            out = _pptx(data)
        elif low.endswith((".html", ".htm")):
            out = _html(data)
        elif low.endswith((".md", ".markdown")):
            out = _markdown(data.decode("utf-8-sig", "replace"))
        else:
            out = _plain(data.decode("utf-8-sig", "replace"))
        if not low.endswith((".csv", ".tsv", ".xlsx", ".xlsm")):
            out = _lists_from_tables(out)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as err:
        raise ApiError(422, "bad_file", f"{name} could not be read as a {low.rsplit('.', 1)[-1]} file.") from err
    path: list[tuple[int, str]] = []
    total = 0
    kept = []
    for b in out:
        if b["kind"] == "heading" and not b.get("picture"):      # a heading inside a picture is no heading of the document
            level = b["level"] or 1
            while path and path[-1][0] >= level:
                path.pop()
            path.append((level, b["text"][:80]))
        b["section"] = " › ".join(t for _, t in path[-3:])
        marks = [m for m in ("hidden slide" if b.get("hidden") else "", "speaker's notes" if b.get("notes") else "", "from a diagram" if b.get("diagram") else "",
                             "read from a picture" if b.get("picture") else "read from a scan" if b.get("scan") else "", b.get("at") or "") if m]
        if marks:
            b["section"] = " · ".join(x for x in (b["section"], *marks) if x)
        total += len(b["text"]) + sum(len(c) for r in b.get("rows") or [] for c in r)
        if total > MAX_CHARS:                        # a very long file: what follows is not read, and that is said
            kept[0].setdefault("notes", []).append(f"only the first {MAX_CHARS // 1_000_000} million characters of the file")
            break
        kept.append(b)
    return kept


def as_text(blocks: list[dict]) -> str:
    """The blocks as plain text, a line each; a table as its rows."""
    lines = []
    for b in blocks:
        if b["kind"] == "table":
            lines += [" | ".join(c for c in row if c) for row in b["rows"]]
        elif b["text"]:
            lines.append(b["text"])
    return html.unescape("\n".join(lines))[:MAX_CHARS]


def text_of(name: str, data: bytes) -> str:
    """The text of a file, lines kept."""
    return as_text(blocks_of(name, data))
