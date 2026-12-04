# Features

OntoDesk lets you browse, check, query and edit Turtle ontologies in the browser.

## View

| Feature | What it does |
|---|---|
| Graph | Classes, properties, individuals and the ontology header drawn as a graph, coloured by kind and by type |
| Schema view | Large files open showing the schema only; expand a node to reveal its neighbours a batch at a time, collapse it again |
| Show everything | Draws every node at once |
| Neighbours come to you | Selecting a node arranges its neighbours around it and fades everything else |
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
| Quality download | All findings of the open files as one CSV file: severity, check, term, address, message, related terms, file |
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
| Desktop app | The app in its own window, with the computer's own Open and Save dialogs |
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
| Clear history | Remove the earlier versions of one file, or of all files, and of their terms; current contents and unsaved edits stay |
| Remove one file | Take one working copy out of the workspace together with its history, unsaved edits and export location |
| Clear workspace | Remove all working copies, history and unsaved edits. The working copies go to the trash folder; the actual files are not touched |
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
- There is no reasoner and no sign-in: the app is meant for one person on their own machine.
