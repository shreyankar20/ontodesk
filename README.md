# OntoDesk

[![Tests](https://github.com/shreyankar20/ontodesk/actions/workflows/tests.yml/badge.svg)](https://github.com/shreyankar20/ontodesk/actions/workflows/tests.yml)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Browse, check, query and edit Turtle ontologies, as a desktop app or in the browser.

When you save, only the lines you edited change in the file. Comments, order and layout stay as they
were, so a Git diff shows what you changed and nothing else.

![A class selected in the graph, with its details and its lines in the Turtle source](docs/images/05-selected.png)

## What it does

- **See** an ontology as a graph, with a class and property browser, an Inspector and the Turtle source side by side.
- **Check** it with a quality report and SHACL validation, and **ask** it questions with SPARQL.
- **Edit** labels, definitions and relations, and create, rename or delete terms. Before a change is applied you are shown what it affects.
- **Stay safe**: you work on a copy, with undo, earlier versions of every file and every term, and a side-by-side comparison before anything is written back to your file.
- **Keep data out of the file**: load master data from a file or a database into a graph engine and map it to your classes, so the ontology file holds only the model. See [how it works](#instance-data-outside-the-files).

## Download

Get the program for Windows, macOS or Linux from the
[latest release](https://github.com/shreyankar20/ontodesk/releases/latest). There is nothing to install.

Unpack the download to a folder of your choice and start the program in it: `OntoDesk.exe` on Windows
(`OntoDesk-Windows.zip`), `OntoDesk` on Linux (`tar -xzf OntoDesk-Linux.tar.gz`), the app on macOS.

The programs are not signed. On first start Windows shows "Windows protected your PC": choose **More info**,
then **Run anyway**. On macOS, right-click the app and choose **Open**.

## Run from source

With [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer:

```bash
uv run --extra desktop ontodesk-desktop   # in its own window
uv run ontodesk                           # in a browser tab, at http://127.0.0.1:8000
docker compose up -d --build         # in a container, at http://localhost:8010
```

## Instance data outside the files

Master data and other instances can make a Turtle file large. OntoDesk keeps the model in the file and the
instances in a graph engine, and loads them from where they are maintained.

### The four pieces

| Piece                  | What it is                                        | What it holds                                                                                 |
| ---------------------- | ------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| **Data source**  | A CSV or Excel file, PostgreSQL or Snowflake      | The real data, maintained there. OntoDesk only reads it                                       |
| **Mapping**      | A small recipe saved with the workspace           | Which table fills which class, which column is the key, which columns become which properties |
| **Graph engine** | Apache Jena Fuseki, or a store built into the app | A copy of the rows, converted to graph statements                                             |
| **Turtle file**  | Your ontology                                     | The model only: classes and properties                                                        |

```
data source ──read──▶ OntoDesk ──write──▶ graph engine
  a table            (applies the          graph copy
                      mapping)                 ▲
                                               │ read
.ttl file ────────────────────────────▶ OntoDesk screen
  the model
```

### What happens, step by step

The example maps a table `vendor` to a class `Vendor`.

1. **Connect, once.** Add the data source and choose the graph engine under **Data**. With Docker, Fuseki is
   started for you and already selected. Passwords and keys are kept in the app's private folder.
2. **Describe the mapping, once per class.** Under **Data → Mappings**, press **+ New mapping**. OntoDesk reads the
   first rows to learn the column names. You choose the key column and the name column, and tick the columns to
   load with the property each becomes. **Count different values** shows which columns are short lists worth
   loading. A class can be filled from several tables, each with its own key column. Nothing is loaded yet.
3. **Load.** OntoDesk reads the different values of the ticked columns, not every row, and builds an address for
   each instance from its key, so the key `V001` becomes `…/Vendor/V001` whichever table it was found in. It
   writes statements about that address:

   ```
   <…/Vendor/V001>  is a     Vendor
   <…/Vendor/V001>  name     "Acme Paper"
   <…/Vendor/V001>  country  "DE"
   ```

   All statements go to the graph engine in one step, into a named graph that belongs to this mapping. Whatever
   that graph held before is replaced. The Turtle files are copied into the engine as well, each into a graph of
   its own, so the engine has the model next to the data.
4. **Look at it.** Selecting the class shows, in its **Data** section, how many instances the engine holds and
   when they were loaded. In the graph they are drawn around the class with a dashed outline while it is
   selected; clicking one shows everything known about it.
5. **Ask questions.** In the SPARQL tab, **Data store** runs a query on the engine, where one query can use the
   model and the data together.
6. **Keep it current.** **Refresh** repeats the load, so rows that were added, changed or deleted in the source
   show up and nothing old is left over. **Remove loaded data** empties the mapping's graph and keeps the
   mapping. **Delete** removes both.

### Handing it to an application

**Export…** under **Data → Mappings** downloads the loaded instances as a Turtle file of their own, `<model>-data.ttl`.
The data file declares that it imports the model (`owl:imports`), so the two files
belong together and an application can load both without a graph engine of its own. It is a snapshot of what
was last loaded, stamped with the time and the sources; export again after a refresh.

### What never happens

- OntoDesk never writes to a data source.
- Loaded data never goes into the ontology file, so that file stays small and version control only sees changes to
  the model.
- The graph engine is never where data is edited. It is rebuilt from the sources, so if it is lost,
  **Refresh all** restores everything.

## Documentation

| File                                              | What it contains                                                                         |
| ------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| [docs/RUN.md](docs/RUN.md)                         | The commands to start, stop, build and test the app                                      |
| [docs/FEATURES.md](docs/FEATURES.md)               | What the app can do, and its limits                                                      |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md)           | A tour of the screen for a new user, with pictures                                       |
| [docs/DESIGN.md](docs/DESIGN.md)                   | How the repository is organised and how the parts work together                          |
| [docs/TERM_EXTRACTION.md](docs/TERM_EXTRACTION.md) | How terms are found in PDF and Word files, step by step, with the scoring and its limits |
| [CONTRIBUTING.md](CONTRIBUTING.md)                 | How to set up, test and propose a change                                                 |
| [CHANGELOG.md](CHANGELOG.md)                       | What each version contains                                                               |

## Licence

[MIT License](LICENSE)
