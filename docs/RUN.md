# Run

## With Docker (recommended)

The quickest and smoothest way to run the app. On Windows and macOS, Docker Desktop must be running.

```bash
docker compose up -d                # start; then open http://localhost:8010
docker compose logs -f              # watch the log
docker compose down                 # stop
docker compose pull                 # get the newest ready-made image (then `up -d` again)
docker compose up -d --build        # build the image from this folder instead of downloading it
```

The ready-made image is `ghcr.io/shreyankar20/ontodesk`, for Intel/AMD and ARM processors. `latest` is the newest
release; a version such as `ghcr.io/shreyankar20/ontodesk:2.2.1` stays what it is. `ONTODESK_IMAGE` in `.env`
chooses another one. Where the image cannot be downloaded, it is built from this folder.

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
docker compose build --build-arg WITH_SNOWFLAKE=0 --build-arg WITH_DATABRICKS=0   # a smaller image without those two drivers
```

The app and Fuseki run as the owner of their folders on the computer, so files they save are yours whatever
your user id is. `ONTODESK_UID` and `ONTODESK_GID` in `.env` choose the user instead.

Everything the app keeps is in folders next to the compose file. It survives restarts, rebuilds and
`docker compose down`. To back up or move an installation, copy these folders:

| Folder | Holds |
|---|---|
| `workspace/` | Your `.ttl` files and their earlier versions |
| `data/state/` | Saved data sources with their passwords and keys, unsaved drafts |
| `data/fuseki/` | The instance data loaded from data sources |

Data sources are added in the app on the **Data** page; nothing about them is set here.

`data/fuseki/configuration/ontodesk.ttl` describes the dataset Fuseki starts with and switches its SHACL service
on. With another data folder (`ONTODESK_DATA_DIR`), copy that file to the same place there; without it the app
validates loaded data itself.

## Desktop app

A ready-made program for Windows, macOS and Linux is on the
[releases page](https://github.com/shreyankar20/ontodesk/releases/latest): unpack it and start `OntoDesk` in the folder.

To run or build it from source:

```bash
uv run --extra desktop ontodesk-desktop                     # start the app in its own window
uv run python packaging/fetch_fuseki.py                     # fetch Fuseki and make its Java runtime (once)
uv run python packaging/fetch_ocr.py                        # fetch the model that reads text in pictures (once)
uv run --extra build --extra data --extra snowflake --extra databricks python packaging/build.py   # build the program (result in dist/)
```

On Linux the window needs Qt: add `--with "pywebview[qt]"` to the first and the last command.

The built program includes Apache Jena Fuseki, the reasoner and the drivers for PostgreSQL, Oracle, Snowflake, Databricks and Excel files, so it
does everything the Docker setup does. Fuseki starts with the app. Its data and the saved data sources are kept
in the user's application-data folder.

The build result is a folder, `dist/OntoDesk`, with the program in it (an app folder on macOS). Nothing is unpacked
when it starts.

Working together through Git uses the Git installed on the computer and whatever sign-in it already has (an SSH
key, the system's credential store). Install Git from https://git-scm.com if the **Git** button says it is missing.
For a workspace inside WSL, the Windows app uses the Git of that Linux system.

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

The reasoner is a Java program (ROBOT). Docker and the desktop app include it. From source, give Java and the
program: `ONTODESK_ROBOT_JAR=/path/to/robot.jar` (and `ONTODESK_JAVA=/path/to/java` if `java` is not on the PATH).

Data sources need extra parts; add them to any `uv run` command:

```bash
uv run --extra data ontodesk                                 # Excel files, PostgreSQL and Oracle
uv run --extra data --extra snowflake --extra databricks ontodesk   # and Snowflake and Databricks
docker run -d --name fuseki -p 127.0.0.1:3030:3030 -e ADMIN_PASSWORD=choose-one -e FUSEKI_DATASET_1=ontodesk stain/jena-fuseki:5.1.0
```

Without a Fuseki server the app keeps instance data in a store of its own; choose it on the **Data** page.

## Tests

```bash
uv run --extra test pytest -q
```
