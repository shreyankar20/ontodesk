# User guide

A tour of the screen for someone opening the app for the first time. The pictures use a small example
ontology about a library.

## 1. Open a file

Click **Files** in the top bar, then **Open file…** and pick a Turtle file. The app makes a working copy in
its workspace and remembers the file you picked: **Export** later writes back to exactly that file.

**Upload .ttl** adds a copy without remembering where it came from. Use it when Open file is not offered
(the app runs on another machine or in a container); the place to export to can be chosen later in Export.

![Files panel](images/02-files.png)

- Tick one or more files and click **View selected** to change what is shown.
- Uploading a file with the same name replaces it; the earlier content is kept as a version.
- **Delete** moves the file to the workspace trash.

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

Click **Changes**.

![Changes](images/08-changes.png)

| Button | What it does |
|---|---|
| **Save** | Writes your unsaved changes to the workspace file |
| **Discard** | Throws your unsaved changes away |
| **Update** | Brings the content of the actual ontology file into the workspace |
| **Export** | Writes the workspace file to the actual ontology file |
| **History** | Lists earlier versions of the file, what changed in each, and lets you go back |

Each comparison shows the old text on the left and the new text on the right: red lines go away,
green lines come in.

Update and Export work on the file you opened. For an uploaded file, Export asks once where the file
belongs and remembers it; **change…** next to the file's path picks another place. When the app cannot
reach files on your computer, connect a folder (see [RUN.md](RUN.md)) or use **Download a copy**.

## 7. Go back to an earlier version

- **A whole file:** Changes → **History** → pick a version → **Switch to this version**.
- **One term:** select the term, open **Versions** in the Inspector, look at a version, then **Use this
  version**. Only that term changes, as an unsaved edit you can still undo.

## 8. Check quality

Open the **Quality** tab. Findings are grouped by check; click a term in a finding to select it.

![Quality report](images/09-quality.png)

## 9. Ask questions with SPARQL

Open the **SPARQL** tab, pick an example or type a query, and press **Run** (or Ctrl+Enter). Results can
be copied as CSV. Queries can read but not change the data.

![SPARQL](images/10-sparql.png)

## 10. Keep things safe

- Turn **Read-only** on in the toolbar when you only want to look. Any attempt to change something then
  reminds you to turn it off.
- Your actual ontology files change only when you press **Export**.
