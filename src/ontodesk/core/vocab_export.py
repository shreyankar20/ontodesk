"""The vocabulary as a file to hand around, and the same file taken back in.

Export writes one Excel workbook: every term on a row with its definition, other names, source and status, and
beside it the class or property of the ontology that carries the same name. A second sheet lists what is still
open. The same rows can be had as CSV, and the vocabulary itself as SKOS (the file it is kept in).

The workbook is meant to come back. People change definitions in Excel; reading the workbook again shows what
they changed, row by row, before anything is applied. A row is known by its address, so a term that was given
another name is still the same term."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from ontodesk.core import store, vocab
from ontodesk.core.store import ApiError, now_iso
from ontodesk.versions import workspace as wsmod

COLUMNS = ["Name", "Definition", "Also called", "Source", "Status", "Status set", "Broader term", "Suggested", "Possible duplicate",
           "Ontology kind", "Ontology term", "Ontology label", "Ontology file", "Linked by", "Address"]
WIDTHS = [26, 60, 26, 24, 11, 30, 22, 11, 11, 16, 44, 26, 26, 16, 48]
_KINDS = ((OWL.Class, "class"), (RDFS.Class, "class"), (OWL.ObjectProperty, "object property"), (OWL.DatatypeProperty, "data property"), (OWL.AnnotationProperty, "annotation property"))
MAX_ONTOLOGY_BYTES = 30 * 1024 * 1024


def _ontology_names() -> dict[str, dict]:
    """The classes and properties of the ontology files of the workspace, by the name they carry: label or local name.
    Until terms are added to an ontology by the app, the same name is the only tie between the two."""
    root = store.WORKSPACE.root
    out: dict[str, dict] = {}
    if root is None:
        return out
    mine = set(vocab.files())
    files = sorted(p for p in Path(root).rglob("*.ttl") if wsmod.VERSIONS_DIR not in p.parts and p.relative_to(root).as_posix() not in mine)[:40]
    for path in files:
        try:
            if path.stat().st_size > MAX_ONTOLOGY_BYTES:
                continue
            g = Graph().parse(data=path.read_text(encoding="utf-8-sig"), format="turtle")
        except Exception:                             # noqa: BLE001  (a file that cannot be read gives no names; the export still stands)
            continue
        for cls, kind in _KINDS:
            for s in g.subjects(RDF.type, cls):
                if not isinstance(s, URIRef):
                    continue
                labels = [str(o) for p in (RDFS.label, SKOS.prefLabel) for o in g.objects(s, p)]
                local = re.split(r"[#/]", str(s))[-1]
                entry = {"kind": kind, "iri": str(s), "label": labels[0] if labels else "", "file": str(path.relative_to(root))}
                for name in [*labels, local, re.sub(r"(?<=[a-z])(?=[A-Z])", " ", local)]:
                    out.setdefault(vocab._key(name), entry)
    return out


def rows(iris: list[str] | None = None) -> list[dict]:
    """The terms as rows of the export, each with the ontology term of the same name where there is one."""
    listing = vocab.listing()
    terms = listing["terms"]
    by_iri = {t["iri"]: t for t in terms}
    if iris:
        want = set(iris)
        terms = [t for t in terms if t["iri"] in want]
    names = _ontology_names()
    from ontodesk.core import promote
    linked = promote.links()                         # terms that were added to an ontology by the app: the class points back at its term
    out = []
    for t in terms:
        made = linked.get(t["iri"])
        hit = ({"kind": {"class": "class", "object": "object property", "data": "data property", "individual": "individual"}[made["kind"]], "iri": made["iri"], "label": t["label"], "file": made["file"]}
               if made else next((names[k] for k in [vocab._key(t["label"]), *(vocab._key(a) for a in t["alt"])] if k in names), None))
        out.append({"Name": t["label"], "Definition": t["definition"], "Also called": "; ".join(t["alt"]), "Source": t["source"], "Status": t["status"], "Status set": t.get("note") or "",
                    "Broader term": "; ".join(by_iri[b]["label"] for b in (t.get("broader") or [])[:1] if b in by_iri), "Suggested": "yes" if t["suggested"] else "",
                    "Possible duplicate": "yes" if t.get("duplicate") else "", "Ontology kind": hit["kind"] if hit else "", "Ontology term": hit["iri"] if hit else "",
                    "Ontology label": hit["label"] if hit else "", "Ontology file": hit["file"] if hit else "", "Linked by": "made from this term" if made else "the same name" if hit else "", "Address": t["iri"]})
    return out


def _open_items(data: list[dict]) -> list[list[str]]:
    out = []
    for r in data:
        if not r["Definition"].strip():
            out.append([r["Name"], "No definition", r["Address"]])
        if r["Possible duplicate"]:
            out.append([r["Name"], "May be the same as another term", r["Address"]])
        if r["Suggested"]:
            out.append([r["Name"], "Suggested, not reviewed yet", r["Address"]])
    return out


def workbook(iris: list[str] | None = None) -> bytes:
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError as err:
        raise ApiError(501, "missing", "Writing Excel files needs the data extras of the app. The CSV export works without them.") from err
    data = rows(iris)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Terms"
    ws.append(COLUMNS)
    for r in data:
        ws.append([r[c] for c in COLUMNS])
    head = Font(bold=True, color="FFFFFF")
    for i, width in enumerate(WIDTHS, 1):
        cell = ws.cell(row=1, column=i)
        cell.font, cell.fill = head, PatternFill("solid", fgColor="5B4A1E" if i <= 9 or i == 15 else "34406B")      # the vocabulary's columns, and the ontology's
        ws.column_dimensions[get_column_letter(i)].width = width
    for row in ws.iter_rows(min_row=2, max_col=3):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    todo = wb.create_sheet("Open items")
    todo.append(["Name", "What is open", "Address"])
    for line in _open_items(data):
        todo.append(line)
    for i, width in enumerate((30, 36, 48), 1):
        todo.cell(row=1, column=i).font = Font(bold=True)
        todo.column_dimensions[get_column_letter(i)].width = width
    from ontodesk.core import taxonomy
    lines = taxonomy.outline({r["Address"] for r in data} if iris else None)      # the trees of the terms in this file
    if lines:                                        # the taxonomy: each tree from its top down, a term indented under its broader term
        deep = max(x["level"] for x in lines)
        trees = wb.create_sheet("Trees")
        trees.append([f"Level {i}" for i in range(1, deep + 1)] + ["Status", "Definition", "Path", "Address"])
        for x in lines:
            trees.append([x["label"] if i == x["level"] else "" for i in range(1, deep + 1)] + [x["status"], x["definition"], x["path"], x["iri"]])
        for i in range(1, deep + 5):
            trees.cell(row=1, column=i).font = Font(bold=True)
            trees.column_dimensions[get_column_letter(i)].width = 26 if i <= deep else (12, 60, 60, 48)[i - deep - 1]
        trees.freeze_panes = "A2"
    about = wb.create_sheet("Read me")
    for line in ([f"Vocabulary exported on {now_iso()[:10]}: {len(data)} terms."],
                 ["Change Name, Definition, Also called (separate names with ;), Source or Status, and import the workbook again in the app."],
                 ["The app shows what changed before it applies anything. A row is known by its Address: do not change that column."],
                 ["A row without an Address is taken as a new term. Status is draft, reviewed or approved."],
                 ["The ontology columns are for reading: they name the class or property that carries the same name. Changing them changes nothing."],
                 ["Broader term names the term a term stands under. Change the name there (or empty the cell) to move the term; the app shows the move before it applies it."],
                 ["The Trees sheet shows the taxonomy of the terms in this file, each tree from its top down. It is for reading."]):
        about.append(line)
    about.column_dimensions["A"].width = 120
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def as_csv(iris: list[str] | None = None) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(COLUMNS)
    for r in rows(iris):
        w.writerow([r[c] for c in COLUMNS])
    return ("﻿" + out.getvalue()).encode("utf-8")       # with the mark Excel needs to read umlauts


def build(kind: str, iris: list[str] | None = None, broader: bool = False) -> tuple[str, bytes, str]:
    """(file name, content, media type) of an export: `xlsx`, `csv`, or `ttl` (SKOS for other tools). `iris` narrows
    it to some terms; with `broader`, the terms above them come along, so that none stands under a missing term."""
    if iris and broader:
        from ontodesk.core import taxonomy
        iris = taxonomy.with_broader(iris)
    if kind == "csv":
        return "vocabulary.csv", as_csv(iris), "text/csv; charset=utf-8"
    if kind == "ttl":
        if not vocab._path().is_file():
            raise ApiError(404, "not_found", "There is no vocabulary yet.")
        from ontodesk.core import taxonomy
        return Path(vocab.current()).name, taxonomy.for_other_tools(iris).encode("utf-8"), "text/turtle; charset=utf-8"
    if kind != "xlsx":
        raise ApiError(422, "bad_request", "The export is xlsx, csv or ttl.")
    return "vocabulary.xlsx", workbook(iris), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def save(folder: str, kind: str, iris: list[str] | None = None, replace: bool = False, broader: bool = False) -> dict:
    """Write the export into a folder the user chose."""
    try:
        here = Path(folder).expanduser()
        if not folder.strip() or not here.is_absolute():
            raise ValueError
        here = here.resolve()
    except (OSError, ValueError, RuntimeError):
        raise ApiError(400, "bad_path", "Choose a folder first.") from None
    if not here.is_dir():
        raise ApiError(404, "not_found", f"{here} is not a folder.")
    name, content, _ = build(kind, iris, broader)
    path = here / name
    if path.exists() and not replace:
        raise ApiError(409, "exists", f"{name} is already in that folder.")
    try:
        wsmod.atomic_write(path, content)
    except OSError as err:
        raise ApiError(500, "write_failed", f"Could not write {name}: {err.strerror or err}") from err
    return {"name": name, "path": str(path)}


# ---------------------------------------------------------------- taking the workbook back in

def is_export(name: str, data: bytes) -> bool:
    """Whether a spreadsheet is one this app exported: its first sheet has the columns Name, Status and Address."""
    try:
        head = _sheet(name, data)[0]
    except Exception:                                 # noqa: BLE001
        return False
    return {"Name", "Status", "Address"} <= set(head)


def _sheet(name: str, data: bytes) -> list[list[str]]:
    if name.lower().endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except (ImportError, zipfile.BadZipFile, KeyError, ValueError, OSError) as err:
            raise ApiError(422, "bad_file", f"{name} could not be read as an Excel file.") from err
        try:
            ws = wb["Terms"] if "Terms" in wb.sheetnames else wb.worksheets[0]
            out = [[("" if v is None else str(v)).strip() for v in r] for r in ws.iter_rows(values_only=True)]
        finally:
            wb.close()
        return [r for r in out if any(r)]
    text = data.decode("utf-8-sig", "replace")
    return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]


def compare(name: str, data: bytes) -> dict:
    """What a workbook that comes back would change: new terms, and terms whose name, definition, other names,
    source or status differ from the vocabulary. Nothing is applied."""
    sheet = _sheet(name, data)
    if not sheet or not {"Name", "Status", "Address"} <= set(sheet[0]):
        raise ApiError(422, "bad_file", "That is not a workbook exported from the vocabulary: its first sheet needs the columns Name, Status and Address.")
    head = sheet[0]
    at = {c: head.index(c) for c in ("Name", "Definition", "Also called", "Source", "Status", "Broader term", "Address") if c in head}
    cell = lambda r, c: r[at[c]].strip() if c in at and at[c] < len(r) else ""       # noqa: E731
    have = {t["iri"]: t for t in vocab.listing()["terms"]}
    by_name = {vocab._key(t["label"]): t for t in have.values()}
    label_of = {t["iri"]: t["label"] for t in have.values()}
    in_sheet = {vocab._key(" ".join(cell(r, "Name").split())) for r in sheet[1:]}      # names the workbook itself brings, also new ones
    new, changed, problems, same, seen = [], [], [], 0, set()
    for n, r in enumerate(sheet[1:], 2):
        label = " ".join(cell(r, "Name").split())
        if not label:
            continue
        status = cell(r, "Status").lower() or "draft"
        if status not in vocab.STATES:
            problems.append(f"Row {n} ({label}): the status “{cell(r, 'Status')}” is not draft, reviewed or approved. The row is left out.")
            continue
        alt = sorted({" ".join(a.split()) for a in re.split(r"[;\n]", cell(r, "Also called")) if a.strip()}, key=str.lower)
        row = {"label": label, "definition": cell(r, "Definition"), "alt": alt, "source": cell(r, "Source"), "status": status}
        up = " ".join(cell(r, "Broader term").split()) if "Broader term" in at else None      # None: the workbook has no such column, the tree is left alone
        if up and vocab._key(up) not in by_name and vocab._key(up) not in in_sheet:
            problems.append(f"Row {n} ({label}): its broader term “{up}” is not a term. The term stays where it is.")
            up = None
        if up is not None:
            row["broader"] = up
        iri = cell(r, "Address")
        old = have.get(iri) or (by_name.get(vocab._key(label)) if not iri else None)
        if iri and old is None:
            problems.append(f"Row {n} ({label}): its address is not in the vocabulary (any more). It is offered as a new term.")
        if old is None:
            if vocab._key(label) in by_name or vocab._key(label) in seen:
                problems.append(f"Row {n} ({label}): a term of that name is there already. The row is left out.")
                continue
            seen.add(vocab._key(label))
            new.append({"row": n, **row})
            continue
        fields = {}
        for k in ("label", "definition", "source", "status"):
            if (row[k] or "") != (old[k] or ""):
                fields[k] = [old[k], row[k]]
        if sorted(a.lower() for a in alt) != sorted(a.lower() for a in old["alt"]):
            fields["alt"] = ["; ".join(old["alt"]), "; ".join(alt)]
        was = next((label_of[b] for b in old.get("broader") or [] if b in label_of), "")
        if up is not None and vocab._key(up) != vocab._key(was):
            fields["broader"] = [was, up]
        if fields:
            changed.append({"row": n, "iri": old["iri"], "name": old["label"], "fields": fields, **row})
        else:
            same += 1
    return {"kind": "reimport", "file": name, "new": new, "changed": changed, "same": same, "problems": problems[:40]}


def apply(new: list[dict], changed: list[dict]) -> dict:
    """Apply what the user ticked. Each row by itself: one that cannot be applied (a status the term does not qualify
    for, a name that is taken) is named with its reason, and the others still go in."""
    added = updated = 0
    refused = []
    for row in changed or []:
        try:
            vocab.update(row["iri"], {k: row.get(k) for k in ("label", "definition", "alt", "source", "status")})
            updated += 1
        except ApiError as err:
            refused.append({"name": row.get("label") or row.get("name"), "why": err.detail})
    for row in new or []:
        try:
            vocab.add({k: row.get(k) for k in ("label", "definition", "alt", "source")})
            added += 1
            if row.get("status") in ("reviewed", "approved"):
                made = next(t for t in vocab.listing()["terms"] if vocab._key(t["label"]) == vocab._key(row["label"]))
                got = vocab.set_status([made["iri"]], row["status"])
                if got["refused"]:
                    refused.append({"name": row["label"], "why": f"Added as a draft: {got['refused'][0]['why']}."})
        except ApiError as err:
            refused.append({"name": row.get("label"), "why": err.detail})
    # where a term stands, once every term of the workbook is there: by name, with the guard against a ring
    from ontodesk.core import taxonomy
    by_name = {vocab._key(t["label"]): t["iri"] for t in vocab.listing()["terms"]}
    for row in [*(changed or []), *(new or [])]:
        if "broader" not in row or (row in (changed or []) and "broader" not in (row.get("fields") or {})):
            continue
        me, up = by_name.get(vocab._key(row.get("label") or "")), row.get("broader") or ""
        target = by_name.get(vocab._key(up)) if up else None
        if me is None or (up and target is None):
            continue
        got = taxonomy.move([me], target)
        refused += [{"name": x["label"], "why": f"Not moved under {up}: {x['why']}."} for x in got["refused"]]
    return {"added": added, "updated": updated, "refused": refused}
