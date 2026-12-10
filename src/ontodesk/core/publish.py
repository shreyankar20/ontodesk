"""Publish: hand over one package of what the workspace holds.

A package is a zip with the vocabulary (as SKOS for other tools, and as an Excel workbook), the ontology files, the
mappings as R2RML, the loaded data if wanted, and a documentation page a person can read without the app: the terms
with their definitions, the trees, and the classes and properties. A read-me and a manifest say what is inside.

Every package that is made is noted in the workspace (`.ontodesk/published.json`), with its version, date, notes
and counts. In a Git repository the commit can be marked with the version as a tag."""
from __future__ import annotations

import hashlib
import html
import io
import json
import re
import zipfile
from pathlib import Path

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from ontodesk import __version__
from ontodesk.core import promote, store, taxonomy, vocab, vocab_export
from ontodesk.core.store import ApiError, lock, now_iso
from ontodesk.versions import workspace as wsmod

_MAX_BYTES = 16 * 1024 * 1024
_VERSION = re.compile(r"[\w][\w.\-]{0,30}")


def _history_path() -> Path:
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "Publishing needs a workspace.")
    return store.WORKSPACE.root / ".ontodesk" / "published.json"


def history() -> list[dict]:
    try:
        got = json.loads(_history_path().read_text(encoding="utf-8"))
        return got if isinstance(got, list) else []
    except (OSError, ValueError, ApiError):
        return []


def _name() -> str:
    """What the package is called: after the folder of the workspace."""
    root = store.WORKSPACE.root
    return re.sub(r"[^\w.\-]+", "-", root.name).strip("-.") or "model"


def _ontology(f: dict) -> dict | None:
    """What an ontology file holds, for the documentation: its classes and properties with their words."""
    try:
        if f["path"].stat().st_size > _MAX_BYTES:
            return None
        g = Graph().parse(data=f["path"].read_text(encoding="utf-8-sig"), format="turtle")
    except Exception:                                 # noqa: BLE001  (a file that cannot be read is listed without its terms)
        return None

    def label(s) -> str:
        got = sorted((o for p in (RDFS.label, SKOS.prefLabel) for o in g.objects(s, p)), key=lambda o: (getattr(o, "language", None) not in (None, vocab.LANG), str(o)))
        return str(got[0]) if got else re.sub(r"(?<=[a-z])(?=[A-Z])", " ", re.split(r"[#/]", str(s))[-1])

    def said(s) -> str:
        got = [str(o) for p in (SKOS.definition, RDFS.comment) for o in g.objects(s, p)]
        return got[0] if got else ""

    def names(s, p) -> list[str]:
        return sorted(label(o) for o in g.objects(s, p) if isinstance(o, URIRef) and o != OWL.Thing)
    classes = sorted(({"iri": str(s), "label": label(s), "definition": said(s), "under": names(s, RDFS.subClassOf)}
                      for s in set(g.subjects(RDF.type, OWL.Class)) if isinstance(s, URIRef)), key=lambda c: c["label"].lower())
    props = []
    for kind, cls in (("links to", OWL.ObjectProperty), ("value", OWL.DatatypeProperty)):
        for s in set(g.subjects(RDF.type, cls)):
            if isinstance(s, URIRef):
                rng = names(s, RDFS.range) if kind == "links to" else [re.split(r"[#/]", str(o))[-1] for o in g.objects(s, RDFS.range)]
                props.append({"iri": str(s), "label": label(s), "definition": said(s), "kind": kind, "of": names(s, RDFS.domain), "to": sorted(rng)})
    onto = next((s for s in g.subjects(RDF.type, OWL.Ontology) if isinstance(s, URIRef)), None)
    return {"name": f["name"], "iri": str(onto) if onto is not None else "", "title": label(onto) if onto is not None else f["name"], "classes": classes,
            "properties": sorted(props, key=lambda p: p["label"].lower()), "individuals": len({s for s in g.subjects(RDF.type, OWL.NamedIndividual)}), "triples": len(g)}


def contents() -> dict:
    """What there is to publish, and what was published before."""
    if store.WORKSPACE.root is None:
        raise ApiError(400, "no_workspace", "Publishing needs a workspace.")
    try:
        listing = vocab.listing()
    except ApiError:
        listing = {"terms": [], "counts": {}}
    try:
        tree = taxonomy.tree()
    except ApiError:
        tree = {"placed": 0, "trees": 0}
    files = []
    for f in promote._ontology_files():
        try:
            size = f["path"].stat().st_size
        except OSError:
            continue
        files.append({"id": f["id"], "name": f["name"], "size": size, "unsaved": f["unsaved"]})
    maps = data = 0
    data_files = []
    try:
        from ontodesk.data import export, mappings
        maps = len(mappings.all_mappings())
        for p in export.plan():
            data_files.append({"file": p["file"], "name": p["name"], "instances": p["instances"]})
            data += p["instances"]
    except Exception:                                 # noqa: BLE001  (without the data part of the app there is simply nothing of it to publish)
        pass
    repo = None
    try:
        from ontodesk.versions import gitrepo
        if gitrepo.top() is not None:
            (code, out, _), tagged = gitrepo._together(lambda: gitrepo.run("status", "--porcelain", check=False), lambda: gitrepo.run("tag", "--list", check=False))
            tags = tagged[1].split()
            repo = {"changed": len([ln for ln in out.splitlines() if ln.strip()]) if code == 0 else 0, "tags": tags[-20:]}
    except Exception:                                 # noqa: BLE001
        repo = None
    past = history()
    return {"name": _name(), "vocabulary": {"terms": len(listing["terms"]), "approved": listing.get("counts", {}).get("approved", 0), "placed": tree.get("placed", 0), "trees": tree.get("trees", 0)},
            "ontology": files, "mappings": maps, "data": {"instances": data, "files": data_files}, "git": repo, "history": past[::-1],
            "suggested": _next_version(past)}


def _next_version(past: list[dict]) -> str:
    """The version after the last one: 1.0 first, then the last number raised by one."""
    if not past:
        return "1.0"
    last = str(past[-1].get("version") or "")
    m = re.search(r"(\d+)(?!.*\d)", last)
    return last[:m.start()] + str(int(m.group(1)) + 1).zfill(len(m.group(1))) + last[m.end():] if m else last + "-2"      # 2026-03 → 2026-04


# ---------------------------------------------------------------- the documentation page

_CSS = """
:root{--bg:#F6F7F9;--surface:#fff;--ink:#151922;--muted:#5C6470;--line:#DDE0E6;--accent:#2F6FDB;--soft:#EEF1F6;--words:#B97A00;--model:#2F6FDB}
@media (prefers-color-scheme:dark){:root{--bg:#0C0F14;--surface:#12161D;--ink:#E9ECF1;--muted:#9AA3B0;--line:#252B36;--accent:#6EA2FF;--soft:#181D26;--words:#F0B545;--model:#6EA2FF;color-scheme:dark}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:1040px;margin:0 auto;padding:28px max(16px,env(safe-area-inset-right,0px)) 60px max(16px,env(safe-area-inset-left,0px))}
h1{margin:0;font-size:30px;line-height:1.15;letter-spacing:-.02em}h2{margin:34px 0 10px;font-size:21px;letter-spacing:-.01em}h3{margin:22px 0 8px;font-size:16px}
.meta{margin:6px 0 0;color:var(--muted)}.notes{margin:14px 0 0;padding:12px 14px;border-left:3px solid var(--accent);background:var(--surface);border-radius:0 10px 10px 0;white-space:pre-wrap}
.nums{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin:18px 0 0}.num{padding:12px 14px;border:1px solid var(--line);border-radius:12px;background:var(--surface)}
.num b{display:block;font-size:24px;line-height:1.1;font-variant-numeric:tabular-nums}.num span{color:var(--muted);font-size:13px}
nav{display:flex;gap:6px 14px;flex-wrap:wrap;margin:18px 0 0;font-size:14px}a{color:var(--accent)}
input[type=search]{width:100%;margin:18px 0 0;padding:10px 12px;font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--line);border-radius:10px}
.tw{overflow-x:auto;border:1px solid var(--line);border-radius:12px;background:var(--surface)}table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:8px 12px;text-align:left;vertical-align:top;border-top:1px solid var(--line)}tr:first-child th{border-top:0;background:var(--soft);font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
td:first-child{font-weight:600;min-width:150px}td small{display:block;font-weight:400;color:var(--muted)}.none{color:var(--muted)}
.tag{display:inline-block;padding:0 8px;border-radius:999px;font-size:12px;font-weight:600;background:var(--soft);color:var(--muted)}.tag.approved{color:#1F8A4C}.tag.reviewed{color:var(--words)}
ul.tree{list-style:none;margin:0;padding:12px 16px;border:1px solid var(--line);border-radius:12px;background:var(--surface)}ul.tree ul{list-style:none;margin:0;padding-left:20px;border-left:1px solid var(--line)}
ul.tree li{padding:2px 0}ul.tree li>span{font-weight:500}.empty{padding:14px;color:var(--muted);border:1px dashed var(--line);border-radius:12px}
footer{margin-top:40px;color:var(--muted);font-size:13px}
"""
_JS = """
const q=document.getElementById('q');
q&&q.addEventListener('input',()=>{const w=q.value.trim().toLowerCase();document.querySelectorAll('tr[data-s]').forEach(r=>{r.hidden=!!w&&!r.dataset.s.includes(w)});});
"""


def _e(text) -> str:
    return html.escape(str(text or ""), quote=True)


def document(version: str, notes: str, files: list[dict], with_vocabulary: bool = True) -> str:
    """One page a person can read without the app: what was published, the terms, the trees, the classes and properties."""
    terms = vocab.listing()["terms"] if with_vocabulary else []
    tree = taxonomy.tree() if with_vocabulary else {"roots": [], "loose": []}
    label = {t["iri"]: t["label"] for t in terms}
    made = promote.links() if terms else {}
    ontos = [o for o in (_ontology(f) for f in files) if o]
    n_classes, n_props = sum(len(o["classes"]) for o in ontos), sum(len(o["properties"]) for o in ontos)
    out = [f"<!doctype html><html lang=\"{vocab.LANG}\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
           f"<title>{_e(_name())} {_e(version)}</title><style>{_CSS}</style></head><body><div class=\"wrap\">",
           f"<h1>{_e(_name())}</h1><p class=\"meta\">Version {_e(version)} · published {now_iso()[:10]}</p>"]
    if notes.strip():
        out.append(f"<div class=\"notes\">{_e(notes.strip())}</div>")
    nums = [(len(terms), "terms"), (tree.get("trees", 0), "trees"), (n_classes, "classes"), (n_props, "properties")]
    out.append("<div class=\"nums\">" + "".join(f"<div class=\"num\"><b>{n:,}</b><span>{_e(what)}</span></div>" for n, what in nums if n) + "</div>")
    links = [("#terms", "Terms") if terms else None, ("#trees", "Trees") if tree["roots"] else None, *[(f"#o{i}", o["title"]) for i, o in enumerate(ontos)]]
    out.append("<nav>" + "".join(f"<a href=\"{h}\">{_e(t)}</a>" for h, t in filter(None, links)) + "</nav>")
    out.append("<input id=\"q\" type=\"search\" placeholder=\"Find a term, a class or a property\" aria-label=\"Find a term, a class or a property\">")
    if terms:
        out.append("<h2 id=\"terms\">Terms</h2><div class=\"tw\"><table><tr><th>Term</th><th>Meaning</th><th>Stands under</th><th>Status</th></tr>")
        for t in terms:
            up = next((label[b] for b in t["broader"] if b in label), "")
            also = f"<small>also: {_e(', '.join(t['alt']))}</small>" if t["alt"] else ""
            cls = f"<small>in the ontology: {_e(re.split(r'[#/]', made[t['iri']]['iri'])[-1])}</small>" if t["iri"] in made else ""
            meaning = _e(t["definition"]) if t["definition"].strip() else "<span class=\"none\">No definition yet</span>"
            out.append(f"<tr data-s=\"{_e((t['label'] + ' ' + ' '.join(t['alt']) + ' ' + t['definition']).lower())}\"><td>{_e(t['label'])}{also}</td><td>{meaning}{cls}</td>"
                       f"<td>{_e(up)}</td><td><span class=\"tag {_e(t['status'])}\">{_e(t['status'])}</span></td></tr>")
        out.append("</table></div>")
    if tree["roots"]:
        def branch(n: dict) -> str:
            kids = "".join(branch(c) for c in n["children"])
            return f"<li><span>{_e(n['label'])}</span>{'<ul>' + kids + '</ul>' if kids else ''}</li>"
        out.append("<h2 id=\"trees\">Trees</h2><p class=\"meta\">The terms from broad to narrow. Terms that are not placed are left out here.</p><ul class=\"tree\">" + "".join(branch(r) for r in tree["roots"]) + "</ul>")
    for i, o in enumerate(ontos):
        out.append(f"<h2 id=\"o{i}\">{_e(o['title'])}</h2><p class=\"meta\">{_e(o['name'])}" + (f" · {_e(o['iri'])}" if o["iri"] else "") + f" · {len(o['classes'])} classes, {len(o['properties'])} properties"
                   + (f", {o['individuals']:,} single things" if o["individuals"] else "") + "</p>")
        if o["classes"]:
            out.append("<h3>Classes</h3><div class=\"tw\"><table><tr><th>Class</th><th>Meaning</th><th>A kind of</th></tr>")
            for c in o["classes"]:
                meaning = _e(c["definition"]) if c["definition"] else "<span class=\"none\">Not described</span>"
                out.append(f"<tr data-s=\"{_e((c['label'] + ' ' + c['definition']).lower())}\"><td>{_e(c['label'])}</td><td>{meaning}</td><td>{_e(', '.join(c['under']))}</td></tr>")
            out.append("</table></div>")
        if o["properties"]:
            out.append("<h3>Properties</h3><div class=\"tw\"><table><tr><th>Property</th><th>Meaning</th><th>Of</th><th>Leads to</th></tr>")
            for p in o["properties"]:
                meaning = _e(p["definition"]) if p["definition"] else "<span class=\"none\">Not described</span>"
                to = _e(", ".join(p["to"])) or ("<span class=\"none\">any thing</span>" if p["kind"] == "links to" else "<span class=\"none\">a value</span>")
                out.append(f"<tr data-s=\"{_e((p['label'] + ' ' + p['definition']).lower())}\"><td>{_e(p['label'])}</td><td>{meaning}</td><td>{_e(', '.join(p['of'])) or '<span class=none>any thing</span>'}</td><td>{to}</td></tr>")
            out.append("</table></div>")
        if not o["classes"] and not o["properties"]:
            out.append("<p class=\"empty\">This file holds no classes or properties.</p>")
    if not terms and not ontos:
        out.append("<p class=\"empty\">Nothing to show: this package holds neither terms nor ontology files that could be read.</p>")
    out.append(f"<footer>Made with OntoDesk {_e(__version__)}.</footer></div><script>{_JS}</script></body></html>")
    return "\n".join(out)


# ---------------------------------------------------------------- the package

def _check(version: str) -> str:
    version = " ".join(str(version or "").split())
    if not _VERSION.fullmatch(version):
        raise ApiError(422, "bad_request", "Give the version a short name without spaces, such as 1.0 or 2026-03.")
    return version


def package(version: str, notes: str, parts: dict) -> tuple[str, bytes, dict]:
    """(file name, the zip, what it holds). `parts`: vocabulary, mappings, data, documentation as true or false;
    ontology as the ids of the files to take (all, when it is not given)."""
    version = _check(version)
    notes = str(notes or "").strip()[:4000]
    all_files = promote._ontology_files()
    want = parts.get("ontology")
    files = [f for f in all_files if want is None or f["id"] in set(want)]
    unsaved = [f["name"] for f in files if f["unsaved"]]
    held: list[tuple[str, bytes]] = []
    counts: dict = {}
    if parts.get("vocabulary", True) and vocab._path().is_file():
        terms = vocab.listing()["terms"]
        if terms:
            held.append(("vocabulary/vocabulary.ttl", taxonomy.for_other_tools().encode("utf-8")))
            try:
                held.append(("vocabulary/vocabulary.xlsx", vocab_export.workbook()))
            except ApiError:                         # without the Excel part of the app: the same rows as plain text
                held.append(("vocabulary/vocabulary.csv", vocab_export.as_csv()))
            counts["terms"] = len(terms)
            counts["placed"] = taxonomy.tree()["placed"]
    for f in files:
        try:
            held.append((f"ontology/{f['name']}", f["path"].read_bytes()))
        except OSError:
            continue
    if files:
        counts["ontologyFiles"] = len(files)
    if parts.get("mappings", True):
        try:
            from ontodesk.data import mappings, r2rml
            if mappings.all_mappings():
                held.append(("mappings/mappings.r2rml.ttl", r2rml.export().encode("utf-8")))
                counts["mappings"] = len(mappings.all_mappings())
        except ApiError:
            raise
        except Exception:                             # noqa: BLE001  (no data part, no mappings to hand over)
            pass
    if parts.get("data"):
        from ontodesk.data import export
        total = 0
        for p in export.plan():
            made = export.build(p["file"])
            held.append((f"data/{made['name']}", made["text"].encode("utf-8")))
            total += made["instances"]
        if total:
            counts["instances"] = total
    if parts.get("documentation", True):
        page = document(version, notes, files, with_vocabulary=bool(parts.get("vocabulary", True)))
        held.append(("documentation.html", page.encode("utf-8")))
    if not held:
        raise ApiError(422, "empty", "There is nothing to publish yet: no terms, no ontology file, no mappings.")
    manifest = {"name": _name(), "version": version, "published": now_iso(), "notes": notes, "madeWith": f"OntoDesk {__version__}", "counts": counts,
                "files": [{"path": path, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()} for path, data in held]}
    read_me = [f"{_name()}, version {version}", f"Published {now_iso()[:10]} with OntoDesk {__version__}", ""]
    if notes:
        read_me += [notes, ""]
    read_me += ["What is in this package", "-----------------------"]
    about = {"documentation.html": "Open this first: the terms, the trees, the classes and the properties, to read in a browser.",
             "vocabulary/vocabulary.ttl": "The terms with their trees, as SKOS: for other tools.", "vocabulary/vocabulary.xlsx": "The terms as an Excel workbook.",
             "vocabulary/vocabulary.csv": "The terms as plain rows.", "mappings/mappings.r2rml.ttl": "How tables of the data sources become instances of the classes, as R2RML."}
    for path, data in held:
        what = about.get(path) or ("An ontology file (OWL, Turtle)." if path.startswith("ontology/") else "Instance data loaded from the data sources (Turtle)." if path.startswith("data/") else "")
        read_me.append(f"{path}  ({len(data):,} bytes)  {what}".rstrip())
    read_me += ["manifest.json  What is listed here, for a program, with a checksum per file.", ""]
    if unsaved:
        read_me += ["Note: these files had unsaved changes in the app when the package was made; the package holds them as saved: " + ", ".join(unsaved), ""]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", "\n".join(read_me))
        z.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        for path, data in held:
            z.writestr(path, data)
    return f"{_name()}-{version}.zip", buf.getvalue(), {**manifest, "unsaved": unsaved}


def _note(manifest: dict, where: str, tag: str | None) -> dict:
    record = {"version": manifest["version"], "published": manifest["published"], "notes": manifest["notes"], "counts": manifest["counts"],
              "files": len(manifest["files"]), "where": where, "tag": tag}
    with lock:
        past = history()
        past.append(record)
        path = _history_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        wsmod.atomic_write(path, json.dumps(past[-200:], indent=1, ensure_ascii=False).encode("utf-8"))
    return record


def _tag(version: str, notes: str) -> str:
    """Mark the commit that is checked out with the version. Refused while files are changed and not committed: the
    tag would name a commit that is not what the package holds."""
    from ontodesk.versions import gitrepo
    if gitrepo.top() is None:
        raise ApiError(400, "no_repo", "This workspace is not a Git repository, so there is nothing to tag.")
    name = version if version.lower().startswith("v") else "v" + version
    if gitrepo.run("status", "--porcelain", check=False)[1].strip():
        raise ApiError(409, "uncommitted", "Some files are changed and not committed. Commit them first, so that the tag marks what the package holds.")
    if name in gitrepo.run("tag", "--list", check=False)[1].split():
        raise ApiError(409, "exists", f"The tag {name} is there already. Give the version another name.")
    code, _, err = gitrepo.run("tag", "-a", name, "-m", notes or f"Version {version}", check=False)
    if code != 0:
        raise ApiError(400, "git", "The tag could not be set. " + gitrepo._plain(err))      # most often: Git does not know a name and email yet
    return name


def publish(version: str, notes: str, parts: dict, folder: str = "", tag: bool = False, replace: bool = False) -> tuple[str, bytes, dict]:
    """Make the package, note it in the workspace, and, if asked, write it into a folder and tag the commit.
    Returns (file name, the zip, the note)."""
    name, data, manifest = package(version, notes, parts)
    where = "downloaded"
    if folder.strip():
        try:
            here = Path(folder).expanduser()
            if not here.is_absolute():
                raise ValueError
            here = here.resolve()
        except (OSError, ValueError, RuntimeError):
            raise ApiError(400, "bad_path", "Choose a folder first.") from None
        if not here.is_dir():
            raise ApiError(404, "not_found", f"{here} is not a folder.")
        path = here / name
        if path.exists() and not replace:
            raise ApiError(409, "exists", f"{name} is already in that folder.")
    made_tag = _tag(manifest["version"], manifest["notes"]) if tag else None
    if folder.strip():
        try:
            wsmod.atomic_write(path, data)
        except OSError as err:
            raise ApiError(500, "write_failed", f"Could not write {name}: {err.strerror or err}") from err
        where = str(path)
    record = _note(manifest, where, made_tag)
    return name, data, {**record, "name": name, "unsaved": manifest["unsaved"], "path": where if folder.strip() else None}
