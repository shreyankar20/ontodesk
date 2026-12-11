# OntoDesk

[![Tests](https://github.com/shreyankar20/ontodesk/actions/workflows/tests.yml/badge.svg)](https://github.com/shreyankar20/ontodesk/actions/workflows/tests.yml)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

OntoDesk is a workbench for building an ontology from start to finish: draft a first version from your
documents, collect the terms, arrange them, model them, connect them to data, check the result and publish it.
It runs in the browser with Docker, or as a desktop app, and keeps everything in plain files on your computer.

![The draft of a base ontology: the questions it should answer, the kinds and concepts, and the sentences behind a concept](docs/images/draft.png)

## The stages

Each stage is one page in the app. None is required: start where your work starts.

| Stage | What you do there |
| --- | --- |
| **Draft** | Let a model draft a base ontology from your documents: the kinds of thing, the concepts with their meaning, and the relations. You correct it and build on it. |
| **Vocabulary** | Collect the terms of your field with their definitions. Type them, import them from Excel or SKOS, or let the app read them out of documents (PDF, Word, PowerPoint, Excel, web pages; English and German). Review and approve them. |
| **Taxonomy** | Arrange the terms from broad to narrow by dragging. The app proposes places from the names and from what the documents say. |
| **Ontology** | Model classes, properties and individuals in Turtle files. See them as a graph, with a browser, an Inspector and the source side by side. Approved terms become classes and properties with one step. |
| **Mapping** | Say which table fills which class. Sources are CSV and Excel files, PostgreSQL, Oracle, Snowflake and Databricks. |
| **Data** | Load the rows as instances into a graph engine, next to the model and outside your files. |
| **Check** | A quality report, SHACL validation, a reasoner and SPARQL queries. |
| **Competency questions** | Put competency questions to an ontology file: a model says, part by part, which ones its classes and relations can answer and what is missing. Every file has its own questions. |
| **Publish** | One zip with the vocabulary, the ontology, the mappings and a documentation page that opens in any browser. Each package gets a version. |

![A class selected in the graph, with its details and its lines in the Turtle source](docs/images/ontology.png)

## What is special about it

- **A base ontology from your documents.** Give PDFs, Word files, slides, mails or a zip. A language model
  proposes the kinds of thing, the concepts with their meaning, the relations and the attributes, each with the
  sentence it rests on. You correct the draft, see it as Turtle, and write it as an ordinary OWL file.
- **Competency questions that are checked.** Say what the ontology must be able to answer. Each question is split
  into simple parts, and you see part by part what is answered, by which classes and relations, and what is
  missing. One button proposes what would close the gaps. Questions come from and go to Excel.
- **One place to choose files.** The files you open in the Files panel are what every page works on: the graph
  shows them together, and Check, Competency questions, Mapping and Data show a section per file.

- **Clean files.** When you save, only the lines you edited change. Comments, order and layout stay, so a Git
  diff shows what you changed and nothing else.
- **Nothing is lost.** You work on a copy, with undo, earlier versions of every file and every term, and a
  comparison before anything is written back.
- **Git inside.** Commit, pull, push, branches and history from the app, shown per term and not only per line.
- **Open standards.** Turtle, OWL, SKOS, SHACL, SPARQL and R2RML. Your work opens in any other tool.
- **An assistant, if you want one.** A language model can suggest terms and definitions. It is off until you
  switch it on, and works with a model on your own computer or an outside service.
- **Your data stays yours.** The app runs on your computer. Data sources are only read, never written.

![Competency questions: each with how the ontology answers it, and what is missing](docs/images/competency.png)

## Get it

### With Docker (recommended)

The quickest and smoothest way to run OntoDesk. With Docker and Git installed:

```bash
git clone https://github.com/shreyankar20/ontodesk.git
cd ontodesk
docker compose up -d
```

Then open http://localhost:8010. Nothing has to be set. Your files go into the `workspace` folder. The first
start downloads the ready-made app; later starts take seconds.

To update: `git pull`, then `docker compose pull` and `docker compose up -d`.

### As a desktop app

If you would rather not use Docker, download the program for Windows, macOS or Linux from the
[latest release](https://github.com/shreyankar20/ontodesk/releases/latest). Unpack it to a folder of your choice
and start the program in it:

| System | Download | Start |
| --- | --- | --- |
| Windows | `OntoDesk-Windows.zip` | `OntoDesk.exe` in the folder |
| macOS | `OntoDesk-macOS.zip` | the OntoDesk app |
| Linux | `OntoDesk-Linux.tar.gz` | `OntoDesk` in the folder |

The programs are not signed. On first start Windows shows "Windows protected your PC": choose **More info**,
then **Run anyway**. On macOS, right-click the app and choose **Open**.

### From source

With [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer:

```bash
uv run ontodesk                           # in a browser tab, at http://127.0.0.1:8000
uv run --extra desktop ontodesk-desktop   # in its own window
```

## First steps

1. Open **Vocabulary** and add a few terms with **+ Term**, or press **Import…** and pick a PDF, Word or Excel file.
2. Open **Taxonomy** and drag narrower terms under broader ones.
3. In **Vocabulary**, press **Add to ontology…** to turn approved terms into classes and properties.
4. Open **Ontology** to see and edit the model. Or start here with **Open file…** if you already have a Turtle file.
5. Open **Publish** and press **Download package**.

**Home** shows at any time where each stage stands and what waits next.

## Documentation

| File | What it contains |
| --- | --- |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | A tour of every page for a new user |
| [docs/FEATURES.md](docs/FEATURES.md) | What the app can do, and its limits |
| [docs/INSTANCE_DATA.md](docs/INSTANCE_DATA.md) | How data sources, mappings and the graph engine work together |
| [docs/TERM_EXTRACTION.md](docs/TERM_EXTRACTION.md) | How terms are found in documents, step by step |
| [docs/DRAFT_PIPELINE.md](docs/DRAFT_PIPELINE.md) | How a draft is made: what the rules do, what the model is asked, and what is checked afterwards |
| [docs/RUN.md](docs/RUN.md) | The commands to start, stop, build and test the app |
| [docs/DESIGN.md](docs/DESIGN.md) | How the repository is organised and how the parts work together |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to set up, test and propose a change |
| [CHANGELOG.md](CHANGELOG.md) | What each version contains |

## Licence

[MIT License](LICENSE). Created by Shreyankar Roy.
