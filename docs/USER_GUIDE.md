# User guide

A tour of the screen for someone opening the app for the first time. The pictures use a small example
ontology about a library.

## 1. Open a file

Click **Files** in the top bar, then **Open file…** and pick a Turtle file. The app makes a working copy in
its workspace.

When the app can see your computer's folders (the desktop app, or started on your own computer) it also
remembers the file you picked: **Export** later writes back to exactly that file. When it runs elsewhere,
for example in a container, it receives a copy only; Export then asks once where the file belongs.

![Files panel](images/02-files.png)

- Tick one or more files and click **View selected** to change what is shown.
- Opening a file with the same name replaces the copy; the earlier content is kept as a version.
- **Delete** moves the file to the workspace trash.
- **Workspace** at the top of the panel shows which workspace you are in. A workspace holds its own set of files with their history, unsaved edits and export locations. Use the menu to switch, to make a **New workspace…**, or to rename or delete the one you are in. Switching closes the open graph; unsaved edits wait in the workspace you left. The app starts in the workspace you used last. The first workspace cannot be deleted, only cleared.
- **Clear…** offers three choices. *One file* lists every file with two buttons: **Clear history** removes its earlier versions, **Remove file** takes it out of the workspace with everything kept about it. *History of all files* removes the earlier versions of every file and term and leaves the files as they are. *Whole workspace* also removes the working copies, which are moved to the workspace trash. Each choice states what will be removed and needs a second click. The actual files are never touched.

## 2. The screen

![Overview](images/03-overview.png)

| Area | Where | What it is for |
|---|---|---|
| Top bar | top | Files, search, and display options for the graph |
| Toolbar | second row | Read-only switch, Undo, Redo and Changes on the left; view buttons on the right |
| Browser | left | Trees of classes and properties, and the list of individuals |
| Graph | middle | The ontology as a picture, with the legend in the corner |
| Inspector, SPARQL, Quality | right, top | Details of the selected term, queries, and the quality report |
| Source | right, bottom | The Turtle text of the file |

Reading the graph:

- **Hexagon**: a class. **Diamond**: a property. **Circle**: an individual, coloured by its type. **Star**: the ontology header.
- An arrow goes from a term to what it points to; the word on the arrow is the relation.
- In the legend, untick a kind to hide it, or click a type to highlight its individuals.

## 3. Find and select a term

Type in the search box (or press `/`), or click a row in the Browser, or click a node.

![A selected class](images/05-selected.png)

- The selected node gets a bright ring, its neighbours are arranged around it, and everything else fades.
- The Inspector shows its definition, types, labels and relations.
- The Source pane jumps to its lines and marks them.
- Click an empty spot in the graph to clear the selection.

## 4. Move around the graph

| To do this | Do this |
|---|---|
| Zoom | Scroll the mouse wheel |
| Move the picture | Drag an empty spot |
| Move one node | Drag it |
| See more around a node | Right-click it and choose **Expand** (schema view) |
| Hide what you expanded | Right-click the node and choose **Collapse** |
| Bring a node to the middle | Right-click it and choose **Center in graph** |
| See its text | Right-click it and choose **Show in source** |
| See the whole picture | **Fit** |
| Start again | **Reset view** |
| Draw every node | **Show everything** (large files open in schema view) |

## 5. Edit a term

Select the term. The Inspector shows it in this order: its name and the things you can do with it,
its definition, its **Values**, its **Relations**, what other terms say about it (**Used by**), and how
much of it is drawn in the graph. Click a section heading to fold it.

Values (labels, definitions and other text or data):

- **Edit** or **✕** next to a value changes or removes it.
- **+ Add** in the Values heading adds a new one.

![Adding a value](images/07-add-value.png)

Relations (what this term says about itself). Each group is one relation in plain words, such as
*is a kind of*, followed by the terms it points to:

![Relations of a term](images/06-relations.png)

- Move the pointer over a term to get **Replace** (point the relation to a different term) and **✕** (remove it).
- **+ Add** in the Relations heading, or one of the buttons under **Add a relation**, adds a new one.

To work on whole terms:

| To do this | Do this |
|---|---|
| Add a term | **+ New term** in the toolbar: choose what it is, its name, label and parent |
| Rename a term | Select it, then **Rename** next to its name. The dialog lists every file where the name is written before anything changes |
| Delete a term | Select it, then **Delete** next to its name. You are shown which terms still point to it |

If a change would break something, or normally goes together with another change, the app tells you
first and you choose whether to go ahead.

Nothing is written to the file yet. The **Changes** button shows how many edits are unsaved, and
**Undo** / **Redo** step through them.

## 6. Save, and everything else about saving

Click **Changes**. The first line says what is waiting across all files, or that everything is saved and
matches the actual files.

Each file then shows a line with the three places a change passes through: **Your edits**, **Workspace copy**
and **Actual file**. A tick between two places means they agree. A coloured dot means something is held up
there, and a block of the same colour below it has the details and the button:

![Changes](images/08-changes.png)

| Block | What it means | Button |
|---|---|---|
| **Not saved yet** | Edits you made that are not in the workspace file yet | **Save** writes them to the workspace file; **Discard** throws them away |
| **Saved, not exported yet** | Saved in the workspace, but not in the actual file yet | **Export…** writes the workspace file to the actual file |
| **The actual file has changed** | The actual file was changed since your copy was taken | **Update…** brings that content into the workspace |

Each block scrolls by itself, and its **↑ ↓** arrows jump to the previous or next change. Unchanged lines of a
term are folded into one row; click it to see them. When a file has both unsaved edits and changes that are
not exported, the blocks are numbered: save first, then export.

When several terms have unsaved edits, each term has its own **Save this term** and **Discard**; **Save all** and
**Discard all** act on the whole file. Edits that build on each other, such as a rename, go together.

In the **Saved, not exported yet** block each term has **Export this term only**, which writes just that term to
the actual file, and **Revert to actual file**, which puts the term in the workspace back to what the actual
file says. A revert arrives as an unsaved edit, so you can look at it and undo it before saving.

A block only appears when it applies. If both the workspace and the actual file changed, one block shows
the differences and offers both buttons.

In every comparison the left side is how it is now and the right side how it will be: red lines go away,
green lines come in. Export and Update open a confirmation first, because they replace a file.

**History**, at the top right of a file, lists its earlier versions, what changed in each, and lets you go back.

Update and Export work on the file you opened. When the app only received a copy, Export asks once where
the file belongs and remembers it; **change…** next to the file's path picks another place. When the app cannot
reach files on your computer, connect a folder (see [RUN.md](RUN.md)) or use **Download a copy**.

## 7. Go back to an earlier version

- **A whole file:** Changes → **History** → pick a version → **Switch to this version**.
- **One term:** each version in History lists the terms it changed; pick one to compare it side by side. To put a
  term back to what the actual file says, use **Revert to actual file** in Changes.

## 8. Check quality

Open the **Quality** tab. It has three parts, each with a count, or a tick when it is clean: **Checks** (what
is wrong in the files), **Shapes** (SHACL, on the files and on loaded data) and **Reasoner**. Click a term in a
finding to select it.
**Reasoner** checks that the ontology does not contradict itself and shows what follows
from it. Choose **ELK** (fast, covers the simpler part of OWL) or **HermiT** (complete, slower) and press **Run
reasoner**. A class that can never have a member is listed with the statements that cause it. Inferred
statements are listed, each with **why?**, which shows the written statements it follows from, and, with **Show inferred links in the graph**, drawn as dashed purple links. Nothing is
written to the files. The reasoner works on the open files, unsaved edits included, not on loaded data.

With shapes open, **Shapes** lists what breaks a shape: terms **in the files**, and instances **in loaded data**.

**Download** saves all findings, those of the open files and those of the loaded data, as one CSV file, one row per finding, including those past the
first ones the tab lists.

![Quality report](images/09-quality.png)

## 9. Ask questions with SPARQL

Open the **SPARQL** tab, pick an example or type a query, and press **Run** (or Ctrl+Enter). Results can
be copied as CSV. Queries can read but not change the data.

![SPARQL](images/10-sparql.png)

## 10. Keep instance data outside the files

Master data and other instances can make a `.ttl` file large. With **Data** in the top bar they live in a graph
engine, and the file keeps only the model.

1. **Graph engine:** where the data is kept. With Docker this is the Fuseki server that is started for you; press
   **Test connection** to check. Without Fuseki, choose **Built into the app**.
2. **Data sources:** add a CSV or Excel file, or a PostgreSQL, Oracle, Snowflake or Databricks connection. Sources are only read.
   Passwords and keys stay on this computer and are not shown again.
3. **Mappings:** press **+ New mapping**. All mappings, for every class, are listed and managed here.
   - Choose the source, the class the rows become, and the **Address of each instance**: where an instance lives;
     `{key}` is replaced by the key. Keep it stable.
   - Each table has its own box. Choose the table (or tick **Use a query instead**), its **Key column**, which
     identifies an instance, and optionally its **Name column**.
   - Tick the columns to load under **Use** and say which property each becomes. A column that is not ticked is
     not read. A column that links to another class is set to **a link to another term**, with the address where
     those terms live. The key column can be ticked too, to keep the key as a property.
   - **Search columns** narrows a long list; **Only used** shows the ticked ones.
   - Each column shows how many different values it has, counted in the first 100,000 rows as soon as the table
     is chosen. **few values** marks a short list such as a code, type or status, which is what is worth loading
     to filter by. **one per row** marks a column that identifies a row: right as the key of a master table, not
     as a list. The columns are ordered by how well they suit master data: short lists first, the fewest values
     first. **Count in the whole table** gives the numbers for all rows; search first to count only some columns.
     On Snowflake the counts are estimates.
   - Choose a table by typing part of its name in the **Table** field.
   - **+ Add another table** fills the same class from one more table, with its own key column and columns. The
     same key in two tables is one instance.
   - Only the different values of the ticked columns are pulled, not every row.
   - **Preview** shows the first rows as they would be loaded. **Save and load** loads everything.
   - **Export…** offers both the loaded data as a Turtle file and all mappings as R2RML, the standard format
     other tools read. **Import R2RML…** makes
     mappings from such a file; choose the data source its tables are in, then press **Load**. Opening an R2RML
     file with **Open file…** offers the same import. Parts of a file
     this app cannot map, such as joins between tables, are listed and left out.
4. **Refresh:** each mapping has **Refresh**; **Refresh all** reloads everything. A refresh replaces the earlier
   load completely.
5. **Remove data:** **Remove loaded data** empties what a mapping loaded and keeps the mapping; it is left out of
   **Refresh all** until you press **Load** on it. **Delete** removes the mapping together with its data.

To hand the data to an application, use **Export…** under **Data → Mappings**. It downloads the loaded
instances as `<model>-data.ttl`, a Turtle file that imports the model. The ontology file itself is not changed.
The data file is a snapshot; export again after a refresh.

A class with data lists its pulled instances in the Inspector, under **Instances from data**. Everything else
about the data is under **Data** in the top bar. In the SPARQL tab,
choose **Data store** to query the model and the data together.

## 11. Keep things safe

- Turn **Read-only** on in the toolbar when you only want to look. Any attempt to change something then
  reminds you to turn it off.
- Your actual ontology files change only when you press **Export**.
