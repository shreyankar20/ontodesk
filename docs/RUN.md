# Run

## Desktop app

```bash
uv run --extra desktop ontodesk-desktop                     # start the app in its own window
uv run --extra build python packaging/build.py         # build the program for this operating system (result in dist/)
```

On Linux the window needs Qt: add `--with "pywebview[qt]"` to either command.

## With Docker

```bash
docker compose up -d --build        # start; then open http://localhost:8010
docker compose logs -f              # watch the log
docker compose down                 # stop
```

Connect the folder that holds your actual ontology files (for Update and Export):

```bash
echo 'ONTODESK_EXPORT_DIR=/path/to/your/ontology-repo' > .env
docker compose up -d
```

Use another folder as the workspace:

```bash
echo 'ONTODESK_WORKSPACE_DIR=/path/to/a/folder' >> .env
docker compose up -d
```

## Without Docker

```bash
uv run ontodesk                                              # then open http://127.0.0.1:8000
uv run ontodesk --port 8080 --host 0.0.0.0
uv run ontodesk --workspace ~/my-ontologies
uv run ontodesk --export-dir ~/my-ontology-repo
uv run ontodesk --protect "reference/*.ttl"
uv run ontodesk --state-dir ~/.local/state/ontodesk
uv run ontodesk --no-local-files                             # upload only: no opening of files by their path
```

## Tests

```bash
uv run --extra test pytest -q
```
