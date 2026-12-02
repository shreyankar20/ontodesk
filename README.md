# OntoDesk

[![Tests](https://github.com/shreyankar20/ontodesk/actions/workflows/tests.yml/badge.svg)](https://github.com/shreyankar20/ontodesk/actions/workflows/tests.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

Browse, check, query and edit Turtle ontologies, as a desktop app or in the browser.

When you save, only the lines you edited change in the file. Comments, order and layout stay as they
were, so a Git diff shows what you changed and nothing else.

![A class selected in the graph, with its details and its lines in the Turtle source](docs/images/05-selected.png)

## What it does

- **See** an ontology as a graph, with a class and property browser, an Inspector and the Turtle source side by side.
- **Check** it with a quality report and SHACL validation, and **ask** it questions with SPARQL.
- **Edit** labels, definitions and relations, and create, rename or delete terms. Before a change is applied you are shown what it affects.
- **Stay safe**: you work on a copy, with undo, earlier versions of every file and every term, and a side-by-side comparison before anything is written back to your file.

## Download

Get the program for Windows, macOS or Linux from the
[latest release](https://github.com/shreyankar20/ontodesk/releases/latest). There is nothing to install.

The programs are not signed. On first start Windows shows "Windows protected your PC": choose **More info**,
then **Run anyway**. On macOS, right-click the app and choose **Open**.

## Run from source

With [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer:

```bash
uv run --extra desktop ontodesk-desktop   # in its own window
uv run ontodesk                           # in a browser tab, at http://127.0.0.1:8000
docker compose up -d --build         # in a container, at http://localhost:8010
```

## Documentation

| File | What it contains |
|---|---|
| [docs/RUN.md](docs/RUN.md) | The commands to start, stop, build and test the app |
| [docs/FEATURES.md](docs/FEATURES.md) | What the app can do, and its limits |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | A tour of the screen for a new user, with pictures |
| [docs/DESIGN.md](docs/DESIGN.md) | How the repository is organised and how the parts work together |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to set up, test and propose a change |
| [CHANGELOG.md](CHANGELOG.md) | What each version contains |

## Licence

[Apache License 2.0](LICENSE)
