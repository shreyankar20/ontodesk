# Design

How the repository is organised and how the parts work together.

## Overview

```
Browser page (HTML + CSS + plain JavaScript, vis-network for the graph)
        │  JSON over HTTP
        ▼
FastAPI application (ontodesk.main)
        │
        ├── api/        endpoints, one module per area
        ├── core/       read Turtle, build the graph model, quality report, SPARQL
        ├── editing/    change Turtle text in place, drafts, impact of a change
        └── versions/   workspace folder, file and term versions, exchange with the ontology files
        │
        ▼
Files on disk: the workspace folder, the state folder, and (optionally) the ontology folder
```

There is no database and no build step. Everything the app keeps is a file.

## Repository layout

```
src/ontodesk/
  main.py              the application, the page, static files, the `ontodesk` command
  desktop.py           the desktop app: server on a local port, a window, the system's file dialogs
  settings.py          where the app's own files are
  api/
    files.py           list, upload, delete, source, download
    view.py            graph, single node, SPARQL, quality report
    editing.py         impact preview, edit, undo, redo, discard, save
    versions.py        file versions, term versions, going back
    exchange.py        compare with, update from and export to the ontology file
    local.py           files on the user's own computer: browse, open from a path, choose where to export
    workspaces.py      list, create, switch, rename and delete workspaces
    data.py            the graph engine, data sources, mappings, and reading instance data back
  core/
    vocabulary.py      IRIs of the RDF / RDFS / OWL / SKOS / SHACL / XSD terms the app knows
    turtle_scan.py     statement boundaries, subjects and line ranges of a Turtle text
    model.py           the graph model: every resource classified, with nodes and edges
    quality.py         quality checks and SHACL validation
    sparql.py          read-only queries with time and row limits
    display.py         short names for terms and statements
    store.py           file lookup, parsing, caches, drafts in memory, configuration
  editing/
    turtle_cst.py      Turtle statement parser that records exact text positions
    turtle_write.py    writes single terms in the file's own style
    edits.py           plans the text edits for an operation and verifies the result
    drafts.py          unsaved changes of a file and what they affect
    impact.py          what a change breaks and what usually changes with it
  data/
    engine.py          the graph engine: a SPARQL server (Fuseki) or a store inside the app
    sources.py         read-only data sources: CSV and Excel files, PostgreSQL, Oracle, Snowflake, Databricks
    mappings.py        table-to-class mappings, loading rows into the engine, reading instances back
    config.py          connection settings, kept in the state folder with their secrets
  versions/
    workspace.py       workspace folder, protection settings, safe file replacement, version store, draft store
    node_versions.py   versions of single terms
    tracking.py        keeps versions up to date when a file enters or changes
    sync.py            which actual file a workspace file belongs to, and how the two compare
    spaces.py          several workspaces: the folder the app starts with is the first, the others live in its `.workspaces` folder
  web/
    index.html         the page (markup only)
    static/css/        app.css (viewer), editor.css (editing, versions, dialogs)
    static/js/         one script per area of the page
tests/                 pytest suite
docs/                  documentation
packaging/             desktop build: launcher, build script, icons
.github/workflows/     builds the desktop app for Windows, macOS and Linux
Dockerfile, docker-compose.yml, pyproject.toml
```

Dependencies between the Python packages go one way: `api` → `editing`, `versions` → `core`.
`core` does not import from `api`.

## Front end

The page is plain JavaScript loaded as ordinary scripts in this order; later scripts use what earlier
ones define.

| Script | Area |
|---|---|
| `base.js` | Vocabulary for display, helpers, Turtle highlighting, page state, lookups |
| `files.js` | Files panel and loading a view |
| `graph.js` | Drawing the graph; schema view with expand and collapse |
| `browser.js` | Class and property trees, individuals list, right-panel tabs |
| `sparql.js` | SPARQL tab |
| `quality.js` | Quality tab |
| `interaction.js` | Right-click menu, gathering neighbours, highlighting, selection |
| `inspector.js` | Inspector |
| `source.js` | Source pane |
| `main.js` | Stats, legend, search, wiring of the controls, start-up |
| `editor.js` | Editing: dialogs, Undo / Redo, Read-only switch, Changes |
| `versions.js` | Versions, comparisons, Update and Export dialogs |
| `data.js` | Data dialog (graph engine, sources, mappings), the Data section of a class, lists of instances |

`main.js` publishes a small bridge object, `window.OntoDesk`, that `editor.js` and `versions.js` use to reach
the viewer (selected term, reload, sections of the Inspector).

The server puts a stamp on every script and style address that changes when a file of the page changes,
and tells the browser to check for a new copy on every load.

## Data on disk

| Place | Content |
|---|---|
| `workspace/` | The Turtle files being worked on |
| `workspace/.ontodesk/versions/<file id>/` | Earlier versions of a file, and `nodes.json` with the versions of its terms |
| `workspace/.ontodesk/trash/` | Deleted files |
| `workspace/.ontodesk/origins.json` | Which actual file each workspace file belongs to |
| `workspace/.ontodesk.toml` | Optional: which files are protected or generated |
| State folder | Unsaved drafts, so they survive a restart |
| Ontology folder (optional) | The actual ontology files; written only by Export |

## How the main flows work

### Viewing

1. `store` reads a file, parses it (Oxigraph, with rdflib as a fallback) and caches the result.
2. `turtle_scan` records where each subject sits in the text.
3. `model` classifies every resource and builds nodes and edges for the selected files together.
4. The page draws the model; the Inspector asks for one node's details when it is selected.

### Editing

1. The page sends an operation: add, remove or replace one statement.
2. `turtle_cst` parses the affected statement and records the position of every part of it.
3. `edits` replaces only that span of text, then parses the whole result again. It must contain exactly
   the old statements, minus what was removed, plus what was added; otherwise the edit is rejected.
4. The operation is added to the file's draft. The file on disk does not change.
5. Save writes the draft's text to the file in one safe replacement and records a new version.

If the file changes on disk while a draft is open, the draft's operations are applied again on top of
the new content, and any that no longer fit are listed.

### Impact of a change

`impact` compares the statements before and after a change and reports three things: what is wrong
afterwards, which second statement normally goes with the one that changed, and which other files
mention the term. It is advice; a change is never refused because of it.

### Versions

- A version number belongs to one content. Going back to earlier content moves the "current" marker
  instead of creating a new number.
- The current content and 5 others are kept per file, and the same per term.
- A term's content is the statements with that term as subject, so a term gets a new version only when
  it changes itself.

### Exchange with the actual files

The workspace holds working copies. Each workspace file can have an origin: the file on the computer it was
opened from, or was told to export to (kept in `workspace/.ontodesk/origins.json`). Update reads the origin and
Export writes to it. A file without an origin is matched by name against the connected ontology folder.
`sync` compares the two term by term and remembers which content was last exchanged, so it can tell
whether the workspace, the actual file, or both have changed since.

Opening files by path is only on when the server runs on the user's own computer: in the desktop app, or
when started by hand on `127.0.0.1`. A server reachable from elsewhere, such as the container, offers
upload only.

### Desktop app

`ontodesk.desktop` starts the same application on a free local port inside one program and shows the page in
a window (pywebview). When the page needs a file it calls `window.pywebview.api.pick_path`, which opens
the system's dialog and returns the path. In a browser the page falls back to its own folder dialog,
served by `api/local.py`. The workspace and drafts live in the user's application-data folder.

### Instance data

`data/` keeps instances out of the `.ttl` files. `engine.py` talks to the graph engine through three operations
(replace a named graph, drop it, run a read query), implemented for a SPARQL server such as Fuseki and for a
store inside the app. `sources.py` reads tables from files, PostgreSQL, Oracle, Snowflake and Databricks, read-only. `mappings.py`
turns the rows of a table into statements and loads them into the mapping's own graph, `urn:ontodesk:data:<id>`;
the ontology files are copied to `urn:ontodesk:model:<file>` so queries see both. Connection settings are in the
state folder (`connections.json`, readable by the user only); mappings are in the workspace
(`.ontodesk/mappings.json`) and hold no data and no passwords.

## Design decisions

| Decision | Reason |
|---|---|
| Edit the text, never re-write the file | Keeps comments, order and layout, so Git diffs show only what changed |
| Verify every edit by parsing again | A mistake in the editor shows up as a rejected edit, not as a damaged file |
| Draft first, save later | Changes can be reviewed, undone and discarded before the file is touched |
| Workspace separate from the ontology files | Experiments are safe; the real files change only on Export |
| Files instead of a database | Nothing to install or migrate; the workspace can be copied or deleted as a folder |
| Plain scripts, no build step | The page can be changed and reloaded without tooling |

## Tests

`tests/` covers the Turtle parser and editor (`test_editing.py`), the endpoints (`test_api.py`),
versions (`test_versions.py`), workspaces (`test_workspaces.py`), exchange (`test_exchange.py`) and impact analysis (`test_impact.py`).
Run them with `uv run --extra test pytest -q`.
