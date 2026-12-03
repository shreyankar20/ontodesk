# Run

## Desktop app

```bash
uv run --extra desktop ontodesk-desktop                     # start the app in its own window
uv run python packaging/fetch_fuseki.py                     # fetch Fuseki and make its Java runtime (once)
uv run --extra build --extra data --extra snowflake python packaging/build.py   # build the program (result in dist/)
```

On Linux the window needs Qt: add `--with "pywebview[qt]"` to the first and the last command.

The built program includes Apache Jena Fuseki and the drivers for PostgreSQL, Snowflake and Excel files, so it
does everything the Docker setup does. Fuseki starts with the app. Its data and the saved data sources are kept
in the user's application-data folder.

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

The compose file also starts **Apache Jena Fuseki**, the graph engine that holds instance data loaded from data
sources. It is reachable from this computer only, at http://localhost:3030 (user `admin`).

Settings go in a `.env` file next to the compose file; `.env.example` lists them all:

```bash
cp .env.example .env                                         # then edit: port, Fuseki password, folders
docker compose up -d
docker compose build --build-arg WITH_SNOWFLAKE=0            # a smaller image without the Snowflake driver
```

Everything the app keeps is in folders next to the compose file. It survives restarts, rebuilds and
`docker compose down`. To back up or move an installation, copy these folders:

| Folder | Holds |
|---|---|
| `workspace/` | Your `.ttl` files and their earlier versions |
| `data/state/` | Saved data sources with their passwords and keys, unsaved drafts |
| `data/fuseki/` | The instance data loaded from data sources |

Data sources are added in the app under **Data → Data sources**; nothing about them is set here.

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

Data sources need extra parts; add them to any `uv run` command:

```bash
uv run --extra data ontodesk                                 # Excel files and PostgreSQL
uv run --extra data --extra snowflake ontodesk               # and Snowflake
docker run -d --name fuseki -p 127.0.0.1:3030:3030 -e ADMIN_PASSWORD=choose-one -e FUSEKI_DATASET_1=ontodesk stain/jena-fuseki:5.1.0
```

Without a Fuseki server the app keeps instance data in a store of its own; choose it under **Data → Graph engine**.

## Tests

```bash
uv run --extra test pytest -q
```
