# Features

OntoDesk is a workbench for building an ontology from start to finish: terms, taxonomy, model, data, checks and
a published package. It runs in the browser with Docker, or as a desktop app.

## The stages

| Feature | What it does |
|---|---|
| Stages | One page per step of the work, listed on the left: Draft, Vocabulary, Taxonomy, Ontology, Mapping, Data, Check, Competency questions, Publish. None is required |
| One file switcher | The Files panel says which files every page works on. Ontology shows them together; Check, Competency questions, Mapping and Data show one section or tab per open file, and what belongs to no open file stands closed under "Other files" |
| Home | Every stage with its figure and what waits there, the next thing to do, what else waits, and what happened lately |
| Where a file is | The Files panel, the Vocabulary page and the note after writing a draft show the full path; a click copies it, and **Open folder** opens the file manager at the file. Under WSL it is the Windows path (`C:\…` or `\\wsl$\…`), in a container the folder on the host |
| Light and dark | A button in the top bar switches; the choice is kept in the browser, and without one the app follows the system |
| About | The version shows at the bottom of the list of stages; a click opens version, author, licence and website |

## Competency questions

| Feature | What it does |
|---|---|
| Questions per file | Every ontology file has its own questions, typed in place or taken from an Excel or CSV file; kept with the workspace. A file can copy the questions of another |
| Two panes | The questions on the left with a mark each; the chosen question in full on the right, part by part, the answer as small boxes (`Defect has cause → Cause`) and what is missing |
| Form of the Excel | Before a questions file is chosen, a window shows the form the app reads (one question per row under the heading "Question") and offers a sample sheet to fill in; on the Competency page and where a draft takes its questions |
| Export | Each question with how it is answered, what is missing and its parts, as Excel or CSV, as a download or into a folder; one sheet per open file; also from the questions of a draft; the file can be imported again |
| Any ontology | The page shows the ontology files open in the Files panel, drafted or not, a tab each with its score |
| Part by part | A question that asks several things is split; each part is marked covered, with the path, or open, with what is missing |
| Close gaps | For a part that is not answered, the model proposes the classes, relations or attributes to add, for one part or for all at once; what you keep is written into the ontology file and the questions are checked again |
| Check again | After a change to the ontology or the questions, one button recounts; an old check is marked as out of date |

## A base ontology from documents

| Feature | What it does |
|---|---|
| Draft | A page of its own. From files or a zip, the model names the kinds of thing, tells concepts from wording, gives each a meaning, arranges them and proposes relations between the kinds |
| Guides | Both optional: a sentence or two about the field, and competency questions. Left empty, the model works out the field from the documents |
| Competency questions | Questions the ontology should answer, typed or from an Excel or CSV file, are split into their simple parts; each part gets a kind and a relation; the review says part by part what is covered and what is missing, and checks again after changes; they are kept in the file |
| Review | The draft as a tree per kind; a click on a concept shows beside it the sentences it rests on, where it can be changed. Each item shows the sentence it rests on and whether its meaning is the document's or drafted; names, meanings, kinds and places can be changed, anything can be unticked |
| Close gaps | For the open parts of the questions the model proposes kinds, relations and attributes, marked as proposed and tied to their question; the cover is counted again |
| Attributes | Values such as a date, a number or a status become datatype properties with an xsd type |
| OWL types | Each row shows what it becomes: Class, Individual, Object property with domain and range, or Datatype property; one particular thing (a case or report number) is marked as an individual and left out unless ticked |
| Preview Turtle | The file as it would be written, before anything is written |
| After writing | The Draft page clears itself; the questions go on under Competency questions as the questions of the new file |
| Write | One button writes a new ontology file (kinds, concepts as classes under them, relations as properties) and, if wanted, the concepts as terms with their tree |
| Clear all (Draft) | Takes out the draft, the files written from it and the terms it added, with their tree; copies go to the workspace's trash |
| Clean up | The model goes through an existing vocabulary and lists the terms that are no concept of the field, with the reason |
| Find a model that works | The models of a service that could do the job are each asked one small question; the list shows which answer well and how fast |

## Vocabulary

| Feature | What it does |
|---|---|
| Terms | Each term has a name, a definition, other names, a source and a status: draft, reviewed or approved. Kept as SKOS in `vocabulary.ttl` |
| Several vocabulary files | A workspace can have several vocabulary files under names you choose; one is being worked on, picked at the top of Vocabulary and Taxonomy, in the import window and in the write bar of a draft. A new one is made by typing its name; a file can be renamed or deleted. The Files panel has a tab for ontology files and one for vocabulary files |
| Read documents | Terms and their definitions are found in PDF, Word and PowerPoint files, spreadsheets, web pages, scans and pictures, in English and German, on your computer |
| Read a zip | A zip of documents is read as the files in it, through all its folders and inner zips, up to 200 files in one go; what is left out is listed with the reason |
| Review list | Proposed terms with relevance and how often they stand in the text; tick what to keep |
| Import and export | Excel and SKOS in both directions; a changed workbook comes back as changes to review |
| Duplicates | Finds terms that mean the same and merges them |
| Clear all | Takes every term and tree out in one action; a copy of the vocabulary goes to the workspace's trash |
| To the ontology | **Add to ontology…** turns terms into classes, properties or individuals with name, definition and a link back to the term; shown as a preview before anything is written |

## Taxonomy

| Feature | What it does |
|---|---|
| Trees | The terms arranged from broad to narrow, one broader term per term, by dragging or with **Place under…** |
| Diagram | The trees are drawn as boxes joined by lines, broad terms on the left and narrower ones to the right; branches fold, the view zooms, fits the width, can be dragged, and can fill the window |
| Proposals | Where a term could belong, from what a document said and from its name; nothing is placed until it is ticked |
| One with the vocabulary | A List and Tree switch on both pages; the broader term shows beside each name; export takes the tree along |

## Assistant

| Feature | What it does |
|---|---|
| Optional | Off until switched on. Works with a model on your own computer or an outside service |
| For terms | Removes wrong proposals, names terms the list lacks, and gives each term its definition: copied from the document where there is one, drafted and marked as such where not |
| Checked | A term is only taken when the document contains it; a definition said to be from the document is compared with the text |

## Publish

| Feature | What it does |
|---|---|
| Package | One zip with the vocabulary (SKOS and Excel), the chosen ontology files, the mappings (R2RML) and, if wanted, the loaded data |
| Documentation page | Terms, trees, classes and properties with a search field, in one file that opens in any browser without the app |
| Versions | Each package gets a version and notes and is listed under **Published before**; it can mark its commit with a Git tag |
| Open points | One line says what other stages still have open; it never blocks |

## View

| Feature | What it does |
|---|---|
| Graph | Classes, properties, individuals and the ontology header drawn as a graph, coloured by kind and by type |
| Schema view | Large files open showing the schema only; expand a node to reveal its neighbours a batch at a time, collapse it again |
| Show everything | Draws every node at once |
| Neighbours come to you | Selecting a node arranges its neighbours around it and fades everything else; the move is animated where the graph is drawn fast enough |
| Layout kept | A file opens in the shape it was left in; dragged nodes stay; **Arrange again** computes a new layout |
| Legend | Counts per kind; tick a kind to hide or show it; click a type to highlight its individuals |
| Search | Find a term by name or label (`/` jumps to the search box) |
| Browser | Trees of classes, object properties and data properties, and a list of individuals, each with a filter |
| Inspector | Everything about the selected term: definition, types, labels and other values, relations |
| Source pane | The Turtle text with the selected term's lines marked, and jumps to the previous / next block |
| Several files at once | Tick up to 10 files to view them as one merged graph |
| Display options | `rdf:type` edges, edge labels, literal values as satellite nodes, node text as local name or label |

## Check and query

| Feature | What it does |
|---|---|
| Quality report | Missing labels and definitions, duplicate labels, undeclared classes and properties, untyped resources, domain and range violations, hierarchy loops, redundant superclass links, orphan classes, deprecated terms still in use |
| Check page | The file being checked is named at the top with how it stands; a tab per open file. Left: the checks that found something, Shapes and Reasoner, each with a count or a tick. Right: the chosen one in full, with how to fix it and its findings |
| Quality download | All findings of the open files as one CSV file: severity, check, term, address, message, related terms, file |
| Git in WSL | A workspace on the WSL drive, opened by the Windows app, uses the Git inside that Linux system with its name, email and SSH keys |
| Git | A workspace as a Git repository: changed files and terms since the last commit, commit, push, pull, what others changed (per term), recent commits, clone a repository as a workspace, branches, history graph, merge and rebase with a side chosen per term where both changed, abort. Uses the Git installed on the computer and its sign-in |
| Git changes per term | Each changed term compared with the last commit side by side; revert one term or a file; commit only the ticked terms |
| Git branches and history | Switch and create branches; the list of commits; per commit the files and terms it changed; the history of one term with before and after |
| Reasoner | ELK or HermiT on the open files: consistency, classes that can never have a member with the statements that cause it, inferred subclass, equivalence and membership; inferred links can be drawn in the graph; nothing is written to the files |
| SHACL on loaded data | The instances in the graph engine are validated against the shapes of the open files, by Fuseki's SHACL service or, where an engine has none, by the app |
| SHACL | Shapes found in the open files are validated and reported with the quality checks |
| SPARQL | Read-only queries with example queries, a 30-second limit, up to 10,000 rows, and copy as CSV |

## Edit

| Feature | What it does |
|---|---|
| Edit values | Add, change and remove labels, definitions and any other text or data value, with language or datatype |
| Edit relations | Add, replace and remove a term's relations: types, superclasses, equivalent and disjoint classes, domain, range, inverse, super-properties, any other relation |
| Create a term | Add a new class, property or individual with its name, label and parent |
| Rename a term | Give a term a new IRI; the name is changed in every workspace file that uses it, and files that cannot be edited are listed |
| Class relationships | A class shows the properties that start from it or point to it, with the class on the other end |
| Add a relation | Link a term to another. Targets are narrowed to the members of the class the relation points to; a relation that does not exist yet can be created on the spot |
| Export or revert one term | In Changes, write a single term to the actual file and leave the others waiting, or put a term in the workspace back to what the actual file says |
| Save or discard one term | In Changes, save or discard the unsaved edits of a single term and leave the others as they are |
| Delete a term | Remove a term from its file, after showing which other terms still point to it |
| Small saves | A save changes only the lines of the statements you edited, so Git diffs and merges stay small |
| Checked edits | Every edit is parsed again and must contain exactly the intended statements, or it is rejected |
| Draft, then save | Edits stay unsaved until you save; drafts survive a restart |
| Undo and redo | Step back and forward through your edits, across files |
| Impact preview | Before a change is applied the app shows what it breaks, what usually changes with it (inverse and symmetric statements, one click to apply), and which other files mention the term |
| Read-only switch | Turn it on to make sure nothing can be changed by accident |
| Protected and generated files | Declare files that must never be edited, or that a script generates, in `.ontodesk.toml` |

## Versions and exchange

| Feature | What it does |
|---|---|
| Desktop app | The app in its own window, with the computer's own Open and Save dialogs and a start screen while it comes up |
| Open a file where it lives | Open a Turtle file from any folder on the computer. You work on a copy, and the app remembers the file: Export writes back to it and Update reads it again |
| Workspace | Every opened file becomes a working copy in the workspace folder; nothing outside it changes until you export |
| Choose where to export | A file that arrived as a copy (dropped, or opened where the app cannot see your folders) can be given a place to export to; the choice is remembered |
| File versions | The current content and the 5 versions before it are kept; you can go back to any of them |
| Terms per version | Each file version lists the terms it changed, with what was added and removed |
| Side-by-side comparison | Unsaved changes, versions and the ontology file are compared term by term: red lines go away, green lines come in |
| Changes | One place for unsaved changes, Save, Discard, Update, Export and History, per file |
| Update | Brings the content of the actual ontology file into the workspace; the app tells you when that file has changed |
| Export | Writes the workspace file to the actual ontology file, after a comparison and a confirmation |
| Download | A copy of any workspace file |
| Trash | A deleted file is moved to the workspace trash folder |
| Clear history | Remove the earlier versions of one file and of its terms, from Changes → History; current contents and unsaved edits stay |
| Workspaces | Keep separate sets of files, each with its own history, unsaved edits and export locations. Create, switch, rename and delete them; the app reopens the one used last |

## Instance data outside the files

| Feature | What it does |
|---|---|
| Graph engine | Instance data, such as master data, is kept in a graph engine and not in the `.ttl` files: Apache Jena Fuseki, or a store built into the app |
| Data sources | Read-only connections to CSV and Excel files, PostgreSQL, Oracle, Snowflake and Databricks; browse tables and preview rows |
| Mappings | Say which table fills which class: the key column, the name column, and for each column the property it becomes, as a value or as a link to another class. Columns whose names match a property are filled in |
| Preview | The first rows as they would be loaded, with counts of rows without a key and repeated keys |
| Data file | Download the loaded instances as a Turtle file of their own, `<model>-data.ttl`, which imports the model |
| Suggest master data | Scan the tables of a source for code lists, lists shared across tables, and identifiers; SQL files mark columns used in filters; ticked suggestions become mappings; CSV download |
| Several tables for one class | A mapping can read several tables, each with its own key column and columns; the same key is one instance |
| Choosing columns | Tick the columns to load; search a long column list; only the different values of the ticked columns are read |
| Different values per column | A count per column on request, marked as a short list, a row identifier or neither |
| R2RML | Export all mappings as R2RML; import mappings from an R2RML file, with a report of what could not be taken over |
| Remove loaded data | Empty what a mapping loaded and keep the mapping for later; deleting a mapping removes its data too |
| Load and refresh | Each mapping fills its own graph in the engine; a refresh replaces it in one step. Every load records when it ran and how many rows it read |
| Data on a class | A class lists the instances pulled for it; they are drawn around it in the graph and can be opened. Mappings are managed in one place, under Data |
| Queries on model and data | The SPARQL tab runs on the open files or on the engine, where the model and the instance data are together |
| Credentials | Passwords and keys are kept in the app's private folder on the computer, never in the workspace, and are not shown again after they are saved |

## Limits

- Turtle files only (`.ttl`, `.turtle`, `.n3`, `.nt`), up to 25 MB each.
- Class expressions such as `hasPart some Wheel` are shown but cannot be edited.
- Statements that carry annotations of their own (`owl:Axiom`) cannot be edited.
- A file with syntax errors, merge-conflict markers or RDF-star is read-only.
- There is no sign-in: the app is meant for one person on their own machine. Working together goes through Git.
- A term has one broader term in the taxonomy.
- Rules (SHACL shapes) in your files are checked; they cannot be written in the app yet.
