# Changelog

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
