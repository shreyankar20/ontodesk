# Changelog

## 2.0.0 (in work)

OntoDesk becomes a pipeline of stages: Vocabulary, Taxonomy, Ontology, Rules, Mapping, Data, Check, Publish.

- **New layout**: the stages down the left, one working area per stage, and **Home**, which shows where each stage stands and what to do next. No stage is required.
- The graph, browser, inspector and source are the **Ontology** stage. Mappings and data sources are the **Mapping** stage. What is loaded and the graph engine are the **Data** stage, with a list of loaded classes. Checks, shapes and the reasoner are the **Check** stage. Files, Git and search stay in the top bar.
- **Vocabulary**: the words your organisation uses, each with a definition, other names, a source and a status (draft, reviewed, approved). Kept as SKOS in `vocabulary.ttl` in the workspace, so Git carries it. Import from a spreadsheet (CSV, Excel), a SKOS file, or glossary text; find the same term under two names and merge; mark many terms at once.
- **Assistant** (off until switched on): a language model on your own computer, or at an address you give, that reads a file and proposes terms with draft definitions. For a sheet it sees the column names and a few values, never the rows; for a document, the phrases that look like terms with a sentence each. Each proposal is compared with the vocabulary (new, already there under another name, same name with another meaning) and waits in a list for you to accept, change or reject. Accepted terms are drafts marked as suggested. The app reads the computer's memory and says which size of model fits; it ships no model. A note about your organisation is given to the model with every question.
- **Documents**: Import reads PDF, Word and PowerPoint files. Without the assistant it lists glossary lines and phrases that look like terms (abbreviations with their long form, capitalised phrases, phrases that come back).
- Docker: an optional model service (`docker compose --profile assistant up -d`).
- Taxonomy, the rule editor and Publish say what they will do; they are built next.
- **New look**: Home draws the pipeline as one line of numbered steps, with what is waiting and what happened lately. Each family of stages has its colour (words, model, data, deliver). The stage list has three states: shown, icons only, hidden. The Ontology toolbar is one row, with the graph options behind **View**. New type, colours and surfaces in both themes.

## 1.3.0

- **Suggest master data**: the app looks the tables of a source over and suggests the columns that hold lists of values: few values that repeat, the same values in several tables (one list fed from all of them), and identifiers. SQL files you give mark the columns used in filters and joins. Tick suggestions, pick or add the class, and the mappings are created; nothing is loaded. The list downloads as CSV.
- Git screen redesigned: a status card with the branch, what is changed, to pull and to push, and one large button for the next step; the three steps Commit, Pull, Push always in view; **Fetch**, **Pull**, **Push** and **Sync** as cards that say what they do; branches as cards; Settings as a tab; **Commit and push** in one click; the app looks for changes by itself when the screen opens.
- Git: **Merge into** and **Rebase onto** on every branch, and pulling by merge or by rebase (Settings). Commits already in the shared repository are never rebased.
- Git: where both sides changed the same thing, the app stops and shows both versions. Choose **Mine** or **Theirs** per term, or per file for files of any kind; a rebase asks step by step. **Abort** puts everything back. A merge or rebase started outside the app is picked up and can be finished or aborted.
- Git: an SSH key with a passphrase works. The app asks for the passphrase when signing in fails and keeps it in memory until it closes; it is never saved. Clearer messages when the server cannot be reached.
- Git changes: files are folded with their counts, long files show the first 50 terms, a search field finds a term or file, and the commit box stays in view.
- Export: save the data file and the R2RML mappings straight into a folder you browse to (**Save**, **Save all**); clearer layout with the classes in a table.

- Mappings: one table can have several key columns, for a list whose values sit in more than one column of the table
- Git: a workspace can be a Git repository. See which files and terms changed since the last commit, commit, push and pull from the app, and see which terms others changed before taking them. Clone a shared repository as a new workspace
- Git changes per term: compare a term with the last commit side by side, put a single term or a whole file back, and commit only the ticked terms of a file
- Git branches: switch, start a new branch, get a branch others made
- Git history is drawn as a graph: each line of work in a column of its own, joined where branches were merged, with branch names and tags on the commits
- Git history: every commit of the branch, the terms each commit changed, and the history of one term with what it said before and after

## 1.2.0

- New data sources: Oracle and Databricks, in Docker and in the desktop app
- The Quality tab has three parts with one look: Checks, Shapes and Reasoner, each with its count
- Reasoner: the Quality tab runs ELK or HermiT on the open files, says whether the ontology is consistent, lists classes that can never have a member with the reason, and shows what is inferred; inferred links can be drawn in the graph. Included in Docker and in the desktop app
- Selecting a term lights up its whole definition, through unnamed nodes to the terms at the end
- Ticking a box in the legend keeps the view and the selection
- SHACL on loaded data: the Quality tab checks the loaded instances against the shapes of the open files; Fuseki does the validation where its SHACL service is on, as it is in Docker and in the desktop app
- Mappings can be exported as R2RML, the W3C standard other tools read, and imported from an R2RML file
- New term: a definition can be given when the term is created

## 1.1.1

- The desktop app can do everything the Docker setup can: it includes Apache Jena Fuseki, which starts with the app, and the drivers for PostgreSQL, Snowflake and Excel files
- The loaded instance data of the desktop app is kept in the user's application-data folder and stays across updates

## 1.1.0

- Instance data outside the files: load tables from CSV and Excel files, PostgreSQL and Snowflake into a graph engine (Apache Jena Fuseki, or a store built into the app) and keep the `.ttl` files to the model
- The loaded data can be exported as a Turtle file of its own that imports the model
- Mappings from a table to a class, with a preview, load and refresh; a class shows its instances; SPARQL runs on model and data together
- One class can be filled from several tables, each with its own key column and columns; the same key is one instance
- Only the ticked columns are read, and each different combination of their values once, so a column of a very large table arrives as its list of values
- Each column of a table shows how many different values it has and whether it is a short list, a row identifier or neither; the columns are ordered by how well they suit master data
- The Quality tab can download all issues of the open files as one CSV file
- Versions are in one place: Changes → History. The Inspector no longer has a Versions section
- Inspector: one **+ Add** menu in plain words replaces the row of buttons; a class lists its relationships with other classes
- New term: a property can be given the class it starts from and what it points to; names are easier to pick from long lists
- Changes: a single term can be exported to the actual file by itself, or reverted to what the actual file says
- Changes: each file's line shows how many terms are waiting to be saved and to be exported

## 1.0.1

- Fixed: selecting a term without labels or other values made the app stop responding
- One **Open file…** button replaces Open file and Upload
- Changes shows, per file, the line from your edits to the workspace copy to the actual file, and what is held up where; unsaved edits, changes that are not exported yet, and changes in the actual file each have their own block
- Add a relation: a relation that does not exist yet can be created from the dialog, and the list of targets is narrowed to the members of the class the relation points to
- Unsaved edits can be saved or discarded one term at a time
- Workspaces: separate sets of files, each with its own history. Create, switch, rename and delete them from the Files panel
- **Clear…** in the Files panel removes the history of one file, the file itself, the history of all files, or the whole workspace
- Fixed: selecting a term in a large graph froze the app for a second or more
- Fixed: a suggestion under a text field could not be picked with the mouse
- Larger graphs are drawn with simpler lines and labels, and edges are hidden while the graph moves

## 1.0.0

First public release.

- Graph view of Turtle ontologies with a class, property and individual browser, an Inspector and the Turtle source
- Quality report, SHACL validation and read-only SPARQL
- Editing of values and relations; create, rename and delete terms. A save changes only the lines that were edited
- Unsaved drafts with undo and redo, and a preview of what a change affects
- Versions of files and of single terms, with side-by-side comparison
- Working copies in a workspace; Export writes to the actual file, Update reads it again
- Desktop app for Windows, macOS and Linux; also runs in a browser, with or without Docker
