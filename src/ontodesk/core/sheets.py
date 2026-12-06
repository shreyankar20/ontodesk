"""A spreadsheet as the app reads it for terms: Excel or CSV.

A sheet is not a text, but it holds the same things a text does: names of things (its column headings, the labels
of a form), lists of kinds (a column that repeats a few values), sentences (a column of descriptions), and
sometimes a glossary. So a sheet is turned into the blocks a document is read into (see `docs`), and from there
the same grammar, scoring and review apply.

Every visible sheet of a workbook is read. Where its heading row is, is found: a title or an empty row above it
does not throw the columns off. Then the sheet is one of three things:

  - a glossary: a column of names beside a column of what they mean. Each row is a term with its definition.
  - a form: labels in one column, what was filled in beside them. The labels are the terms; the values are not.
  - records: one row per thing. The headings are terms; a column of free text is read like a text, cell by
    cell; a column that repeats a few wordy values is a list of kinds, each offered as a term.

A column of people (e-mail addresses, or a heading that says so) is left out, as are numbers, dates and codes."""

from __future__ import annotations

import csv
import io
import re
import zipfile

from ontodesk.core.store import ApiError

KINDS = (".csv", ".tsv", ".xlsx", ".xlsm")
MAX_SHEETS = 20
MAX_ROWS = 200_000             # a guard against runaway files, not a sample: every row up to here is looked at
MAX_COLS = 200
MAX_CELLS_PER_COLUMN = 5000    # different cells of one free-text column that go through the grammar; more are sampled evenly over the sheet
MAX_GLOSSARY_ROWS = 20_000
_NUMBERISH = re.compile(r"[\d\s.,:/%€$£+\-()]+")
_CODE = re.compile(r"[A-Z0-9][A-Z0-9\-_/.]{0,9}")
_TERM_HEAD = ("term", "name", "begriff", "bezeichnung", "concept", "word", "abbreviation", "abkürzung")
_DEF_HEAD = ("definition", "meaning", "description", "explanation", "bedeutung", "beschreibung", "erläuterung", "erklärung")


def is_sheet(name: str) -> bool:
    return name.lower().endswith(KINDS)


def read(name: str, data: bytes) -> list[dict]:
    """The visible sheets of a file, each with its cells as text: [{"name", "rows": [[cell, ...], ...], "cut": [...]}].
    `cut` says in words what of the sheet was not read, when it is larger than the guards allow."""
    if name.lower().endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl
        except ImportError as err:
            raise ApiError(501, "missing", "Reading Excel files needs the data extras of the app.") from err
        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except (zipfile.BadZipFile, KeyError, ValueError, OSError) as err:
            raise ApiError(422, "bad_file", f"{name} could not be read as an Excel file.") from err
        out, visible = [], 0
        try:
            for ws in wb.worksheets:
                if getattr(ws, "sheet_state", "visible") != "visible":
                    continue                          # a hidden sheet is working material, not what the file says
                visible += 1
                if len(out) >= MAX_SHEETS:
                    continue
                rows, cut, wide = [], [], 0
                for n, r in enumerate(ws.iter_rows(values_only=True)):
                    if n >= MAX_ROWS:
                        cut.append(f"only the first {MAX_ROWS:,} rows of {ws.title}")
                        break
                    wide = max(wide, len(r))
                    rows.append([("" if v is None else str(v)).strip() for v in r[:MAX_COLS]])
                rows = _trim(rows)
                if wide > MAX_COLS and any(rows):
                    cut.append(f"only the first {MAX_COLS} of {wide} columns of {ws.title}")
                if rows:
                    out.append({"name": ws.title, "rows": rows, "cut": cut})
        finally:
            wb.close()
        if visible > MAX_SHEETS and out:
            out[0]["cut"].append(f"only the first {MAX_SHEETS} of {visible} sheets")
        return out
    text = data.decode("utf-8-sig", "replace")
    # the separator is the mark most lines have: a title line above the table has none and must not decide it
    lines = [ln for ln in text.splitlines()[:200] if ln.strip()]
    sep = max(",;\t|", key=lambda d: (sum(1 for ln in lines if d in ln), sum(ln.count(d) for ln in lines)))
    rows, cut, wide = [], [], 0
    for n, r in enumerate(csv.reader(io.StringIO(text), delimiter=sep)):
        if n >= MAX_ROWS:
            cut.append(f"only the first {MAX_ROWS:,} rows")
            break
        wide = max(wide, len(r))
        rows.append([c.strip() for c in r[:MAX_COLS]])
    rows = _trim(rows)
    if wide > MAX_COLS:
        cut.append(f"only the first {MAX_COLS} of {wide} columns")
    return [{"name": re.sub(r"\.[^.]+$", "", name.rsplit("/", 1)[-1]), "rows": rows, "cut": cut}] if rows else []


def _trim(rows: list[list[str]]) -> list[list[str]]:
    """Without the empty rows at the end and the empty columns at the right."""
    while rows and not any(rows[-1]):
        rows.pop()
    width = max((max((i + 1 for i, c in enumerate(r) if c), default=0) for r in rows), default=0)
    return [r[:width] + [""] * (width - len(r)) for r in rows]


def _wordy(cell: str) -> bool:
    return bool(re.search(r"[A-Za-zÄÖÜäöüß]{2}", cell)) and not _NUMBERISH.fullmatch(cell)


def layout(rows: list[list[str]]) -> dict:
    """Where the heading row of a sheet is, what stands above it, and its columns and rows below it.

    The heading row is the first row, of the first fifteen that hold anything, in which most filled cells are short
    words and which has rows of data under it. A row above it with a single filled cell is a title."""
    filled = [i for i, r in enumerate(rows) if any(r)][:15]
    best, most = None, 0
    scores = {}
    for i in filled:
        cells = [c for c in rows[i] if c]
        words = [c for c in cells if _wordy(c) and len(c) <= 60]
        below = [r for r in rows[i + 1:i + 6] if any(r)]
        cover = max((sum(1 for k, c in enumerate(rows[i]) if c and k < len(r) and r[k]) for r in below), default=0)
        ok = len(words) >= 2 and len(words) >= 0.6 * len(cells) and below and cover >= max(1, len(cells) // 2)
        scores[i] = len(words) if ok else 0
        most = max(most, scores[i])
    for i in filled:
        if scores[i] and scores[i] >= 0.6 * most:
            best = i
            break
    if best is None:
        return {"header": None, "above": [], "columns": [], "body": [r for r in rows if any(r)]}
    columns, seen = [], set()
    for k, c in enumerate(rows[best]):
        name = c or f"Column {k + 1}"
        while name in seen:
            name += " (2)"
        seen.add(name)
        columns.append(name)
    above = [" ".join(c for c in r if c) for r in rows[:best] if any(r)]
    body = [r for r in rows[best + 1:] if any(r)]
    used = [k for k in range(len(columns)) if rows[best][k] or any(k < len(r) and r[k] for r in body)]
    return {"header": best, "above": above, "columns": [columns[k] for k in used], "body": [[r[k] if k < len(r) else "" for k in used] for r in body]}


def _form(rows: list[list[str]]) -> list[tuple[str, str]] | None:
    """The labels and values of a sheet that is a form: most rows hold a short label and, beside it, what was filled in."""
    filled = [r for r in rows if any(r)]
    if len(filled) < 3:
        return None
    pairs = []
    for r in filled:
        cells = [(k, c) for k, c in enumerate(r) if c]
        if len(cells) == 2 and len(cells[0][1]) <= 45 and _wordy(cells[0][1]):
            pairs.append((cells[0][0], cells[0][1].rstrip(":").strip(), cells[1][1]))
    if len(pairs) < max(3, 0.6 * len(filled)):
        return None
    col = max({k for k, _, _ in pairs}, key=lambda c: sum(1 for k, _, _ in pairs if k == c))
    pairs = [(label, value) for k, label, value in pairs if k == col]
    labels = [label.lower() for label, _ in pairs]
    if len(set(labels)) < 0.9 * len(labels):
        return None                                   # the first column repeats itself: records, not a form
    return pairs


_PEOPLE_HEAD = re.compile(r"\b(owner|contact|poc|responsible|assessor|approver|manager|reviewer|e-?mail|person|employee|user|handled by|checked by|tested by|prepared by)\b")
_MAIL = re.compile(r"[\w.\-]+@[\w\-]+\.\w+")


def _column_kinds(columns: list[str], body: list[list[str]]) -> dict[str, tuple[str, list]]:
    """What each column of a sheet of records is, told from all of its rows, and its different values in the order
    they come: `text` (sentences), `kinds` (a few wordy values that come back), `people`, or `other` (numbers,
    dates, codes, identifiers). For `text` the values come with the row each first stands in."""
    out = {}
    for k, c in enumerate(columns):
        first: dict[str, int] = {}
        filled = wordy = length = 0
        for n, r in enumerate(body, 1):
            v = r[k] if k < len(r) else ""
            if not v:
                continue
            filled += 1
            length += len(v)
            wordy += _wordy(v)
            first.setdefault(v, n)
        values = list(first)
        if not filled:
            out[c] = ("other", [])
            continue
        mails = sum(1 for v in values[:2000] if _MAIL.search(v))
        avg, share = length / filled, wordy / filled
        if mails / min(len(values), 2000) >= 0.25 or _PEOPLE_HEAD.search(c.lower()):
            out[c] = ("people", [])
        elif share >= 0.8 and avg >= 30:
            out[c] = ("text", [(v, first[v]) for v in values])
        elif share >= 0.8 and 2 <= len(values) <= 40 and (len(values) <= 0.5 * filled or filled <= 12) and avg <= 40 \
                and sum(1 for v in values if not _CODE.fullmatch(v)) >= 0.7 * len(values):
            out[c] = ("kinds", [v for v in values if not _CODE.fullmatch(v)])
        else:
            out[c] = ("other", [])
    return out


def _spread(items: list, limit: int) -> list:
    """At most `limit` of the items, taken evenly from the first to the last."""
    if len(items) <= limit:
        return items
    return [items[int(i * len(items) / limit)] for i in range(limit)]


def glossary_columns(columns: list[str], body: list[list[str]]) -> tuple[int, int] | None:
    """The column of names and the column of meanings, where a sheet is a glossary."""
    low = [c.lower() for c in columns]
    t = next((i for i, c in enumerate(low) if any(w in c for w in _TERM_HEAD)), None)
    d = next((i for i, c in enumerate(low) if any(w in c for w in _DEF_HEAD) and i != t), None)
    if t is not None and d is not None:
        return t, d
    if len(columns) == 2 and len(body) >= 3:          # two columns without telling headings: short names beside sentences
        a = [r[0] for r in body if r[0]]
        b = [r[1] for r in body if len(r) > 1 and r[1]]
        if a and b and sum(map(len, a)) / len(a) <= 35 and sum(map(len, b)) / len(b) >= 40 and len(set(a)) >= 0.9 * len(a):
            return 0, 1
    return None


def _block(kind: str, text: str = "", **more) -> dict:
    return {"kind": kind, "text": " ".join(text.split()), "level": None, "page": None, "section": "", "strong": [], **more}


def blocks_of(name: str, data: bytes) -> list[dict]:
    """A spreadsheet as blocks: per sheet a heading, then what the sheet is made of (see the top of this file).
    The heading of a sheet carries `notes`: what of it was not read, in words."""
    sheets = read(name, data)
    if not sheets:
        raise ApiError(422, "empty", "That file has no rows.")
    out: list[dict] = []
    for sheet in sheets:
        notes = list(sheet.get("cut") or [])
        out.append(_block("heading", sheet["name"], level=1, notes=notes))
        form = _form(sheet["rows"][:5000])
        lay = layout(sheet["rows"])
        gloss = glossary_columns(lay["columns"], lay["body"][:5000]) if lay["header"] is not None else None
        if gloss is None and form is not None:
            # a form: the labels are what the sheet talks about; a value that is a sentence is read as one
            out.append(_block("table", rows=[[label for label, _ in form]], at="labels of the form"))
            for n, (label, value) in enumerate(form, 1):
                if _wordy(value) and len(value) >= 25:
                    out.append(_block("text", value, at=f"{label} · row {n}", field=True))
            continue
        if lay["header"] is None:
            lines = _spread([" ".join(c for c in r if c) for r in lay["body"]], MAX_CELLS_PER_COLUMN)
            if len(lay["body"]) > len(lines):
                notes.append(f"{len(lines):,} of {len(lay['body']):,} rows of {sheet['name']}, spread over the sheet")
            out += [_block("text", line) for line in lines]
            continue
        out += [_block("text", line) for line in lay["above"] if _wordy(line)]
        columns, body = lay["columns"], lay["body"]
        if gloss is not None:
            t, d = gloss
            rows = [[r[t], r[d]] for r in body if r[t] and r[d]]
            if len(rows) > MAX_GLOSSARY_ROWS:
                notes.append(f"only the first {MAX_GLOSSARY_ROWS:,} of {len(rows):,} rows of the glossary {sheet['name']}")
                rows = rows[:MAX_GLOSSARY_ROWS]
            out.append(_block("table", rows=[["Term", "Definition"], *rows], at=f"{columns[t]} and {columns[d]}"))
            rest = [c for i, c in enumerate(columns) if i not in (t, d)]
            if rest:
                out.append(_block("table", rows=[rest], at="column headings"))
            continue
        kinds = _column_kinds(columns, body)
        out.append(_block("table", rows=[[c for c in columns if kinds[c][0] != "people"]], at="column headings"))
        for c in columns:
            kind, values = kinds[c]
            if kind == "kinds":                       # every different value of the whole column
                out.append(_block("table", rows=[[c], *[[v] for v in values]], at=f"values of {c}", category=True))
            elif kind == "text":                      # every different cell; of very many, an even sample from the first row to the last
                taken = _spread(values, MAX_CELLS_PER_COLUMN)
                if len(taken) < len(values):
                    notes.append(f"{len(taken):,} of {len(values):,} different cells of {c}, spread over the sheet")
                out += [_block("text", v, at=f"{c} · row {n}") for v, n in taken]
    return out
