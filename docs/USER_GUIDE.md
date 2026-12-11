# User guide

A tour of the app for someone opening it for the first time. The pictures use a small example
ontology about a library.

## The app at a glance

![Home](images/home.png)

The list on the left holds the **stages** of the work. Each is one page, and none is required:

| Stage | What it is for |
|---|---|
| Draft | A base ontology drafted from your documents, for you to correct |
| Vocabulary | The terms of your field with their definitions |
| Taxonomy | The terms arranged from broad to narrow |
| Ontology | Classes, properties and individuals in Turtle files: graph, browser, Inspector and source |
| Mapping | Which table fills which class |
| Data | The graph engine and the instances loaded into it |
| Check | Quality report, shapes, reasoner |
| Competency questions | Questions put to the ontology: which can it answer |
| Publish | One package with everything, and a documentation page |

**Home** shows where each stage stands and what to do next. The top bar holds **Files**, the search field, **Git**,
the **Assistant** and the button for light or dark (without a choice, the app follows the system). The version stands at the bottom of the list; a click on it opens **About**.

**Where a file is.** The Files panel shows the full path under each file, and the Vocabulary page shows the path of
the vocabulary. A click copies it, to paste into your file manager; **Open folder** beside it opens the file manager
with the file selected (not in a container, where the app cannot reach your desktop). When the app runs inside WSL, the path is the
one Windows Explorer takes (`C:\…` or `\\wsl$\…`); in a container it is the folder on the host.

Sections 1 to 9 below describe the **Ontology** and **Check** pages. The other stages have their own sections
further down.

## 1. Open a file

Click **Files** in the top bar, then **Open file…** and pick a Turtle file. The app makes a working copy in
its workspace.

When the app can see your computer's folders (the desktop app, or started on your own computer) it also
remembers the file you picked: **Export** later writes back to exactly that file. When it runs elsewhere,
for example in a container, it receives a copy only; Export then asks once where the file belongs.

![Files panel](images/02-files.png)

- Tick one or more files and click **View selected** to change what is shown.
- The files you open here are the files every page works on. **Ontology** shows them together. **Check**,
  **Competency**, **Mapping** and **Data** show what belongs to them: with several files open, one section (or tab)
  per file. Opening a file from one of these four pages leaves that page showing.
- Opening a file with the same name replaces the copy; the earlier content is kept as a version.
- **Delete** moves the file to the workspace trash.
- **Workspace** at the top of the panel shows which workspace you are in. A workspace holds its own set of files with their history, unsaved edits and export locations. Use the menu to switch, to make a **New workspace…**, or to rename or delete the one you are in. Switching closes the open graph; unsaved edits wait in the workspace you left. The app starts in the workspace you used last. The first workspace cannot be deleted.
- To drop the earlier versions the app keeps of a file, open **Changes → History** and press **Clear history…**. The file stays as it is.

## 2. The screen

The **Ontology** page:

![The Ontology page](images/ontology.png)

| Area | Where | What it is for |
|---|---|---|
| Top bar | top | Files, search, Git and the Assistant |
| Toolbar | second row | Browser and Read-only switches, Undo, Redo, Changes and New term on the left; view buttons on the right |
| Browser | left | Trees of classes and properties, and the list of individuals |
| Graph | middle | The ontology as a picture, with the legend in the corner |
| Inspector, SPARQL | right, top | Details of the selected term, and queries |
| Source | right, bottom | The Turtle text of the file |

The quality report is on the **Check** page.

Reading the graph:

- **Hexagon**: a class. **Diamond**: a property. **Circle**: an individual, coloured by its type. **Star**: the ontology header.
- An arrow goes from a term to what it points to; the word on the arrow is the relation.
- In the legend, untick a kind to hide it, or click a type to highlight its individuals.

## 3. Find and select a term

Type in the search box (or press `/`), or click a row in the Browser, or click a node.

![A selected class](images/05-selected.png)

- The selected node gets a bright ring, its neighbours are arranged around it, and everything else fades. The neighbours go back to their place when you select something else.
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
| Compute a new layout | **View → Arrange again** |

The layout is kept: a file opens in the shape you left it, and a node you drag stays where you put it.
Selecting a term moves the view to it and brings its neighbours onto a ring around it; they go back when the
selection moves on.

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

### In a workspace that is a Git repository

There the file you save is the real file, so saving is shorter:

- **Review and save · N** in the toolbar (or Ctrl+S) opens your edits beside the saved file. Nothing is written
  before you have seen it.
- There, **Save N edits** writes them all to the files, or save and discard term by term. The message then says how
  many files wait to be committed in **Git**.
- Export, Update and the app's own History are not offered: Git does that with commits, pull and its history.

## 7. Go back to an earlier version

- **A whole file:** Changes → **History** → pick a version → **Switch to this version**.
- **One term:** each version in History lists the terms it changed; pick one to compare it side by side. To put a
  term back to what the actual file says, use **Revert to actual file** in Changes.

## 8. Check quality

Open the **Check** page. The line at the top says how the file stands and which file it is; **Other file…**
opens the Files panel. With several files open, each file has a tab with its count, and the page shows the
findings of that file (a finding belongs to the file that defines its term).

On the left stand the checks that found something, each with its count, then **Shapes** (SHACL, on the files and
on loaded data) and **Reasoner**, and the checks that passed. A click shows it in full on the right: what the check
looks for, how to fix it, and the findings. Click a term in a finding to go to it. Each part has its own button to
run it anew: **Check again** for the checks, **Check shapes again** for the shapes, **Run again** for the reasoner.

**Reasoner** checks that the ontology does not contradict itself and shows what follows
from it. Choose **ELK** (fast, covers the simpler part of OWL) or **HermiT** (complete, slower) and press **Run
reasoner**. A class that can never have a member is listed with the statements that cause it. Inferred
statements are listed, each with **why?**, which shows the written statements it follows from, and, with **Show inferred links in the graph**, drawn as dashed purple links. Nothing is
written to the files. The reasoner works on all open files together, unsaved edits included, not on loaded data.

With shapes open, **Shapes** lists what breaks a shape: terms **in the files**, and instances **in loaded data**.

**Download** saves all findings, those of the open files and those of the loaded data, as one CSV file, one row per finding, including those past the
first ones the tab lists.

![Quality report](images/09-quality.png)

## 9. Ask questions with SPARQL

Open the **SPARQL** tab, pick an example or type a query, and press **Run** (or Ctrl+Enter). Results can
be copied as CSV. Queries can read but not change the data.

![SPARQL](images/10-sparql.png)

## 10. Keep instance data outside the files

Master data and other instances can make a `.ttl` file large. With the **Mapping** and **Data** pages they live in a graph
engine, and the file keeps only the model.

1. **Graph engine:** where the data is kept. With Docker this is the Fuseki server that is started for you; press
   **Test connection** to check. Without Fuseki, choose **Built into the app**.
2. **Data sources:** add a CSV or Excel file, or a PostgreSQL, Oracle, Snowflake or Databricks connection. Sources are only read.
   Passwords and keys stay on this computer and are not shown again.
3. **Mappings:** press **+ New mapping**. All mappings, for every class, are listed and managed here. With files
   open, the list has a section per file, holding the mappings for the classes of that file; mappings for classes
   of no open file stand under **Other files**, closed. **Loaded data** on the Data page is sorted the same way.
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
   - **+ another key column** adds a further column of the same table that holds values of the list, such as a
     second currency column. Each value still becomes one instance.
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

**Finding what to map.** **Suggest master data…** on the **Mapping** page looks at the first rows of the tables
you choose and lists the columns that hold master data: a **code list** (few values that repeat), a list **shared
across tables** (the same values in several tables, mapped as one class), and, on their own tab, **identifiers** (a
different value in every row). Give it SQL files and columns they filter, join or group by are marked. Amounts,
dates and free text are left out. Tick the lists you want, pick the class (the app fills it in when a class has the
same name; **New…** adds one), and press **Create mappings**. Nothing is loaded until you press **Load**. The scan
only reads, runs when you start it, and can be stopped; **Download CSV** gives the whole list.

To hand the data to an application, use **Export…** on the **Mapping** page. It gives the loaded
instances as `<model>-data.ttl`, a Turtle file that imports the model, and the mappings as `mappings.r2rml.ttl`.
Choose a folder with **Browse…** and press **Save** on a file or **Save all**, or use **Download**. A file that is
already in the folder is only replaced after you press **Replace**. The ontology file itself is not changed.
The data file is a snapshot; export again after a refresh.

A class with data lists its pulled instances in the Inspector, under **Instances from data**. Everything else
about the data is on the **Mapping** and **Data** pages. In the SPARQL tab,
choose **Data store** to query the model and the data together.

### A workspace opened on another computer

Mappings are kept in the workspace folder; connections are kept on each computer and are never copied. So when a
workspace folder is opened on another computer, or after the app was installed again, its mappings have no source.
The Mapping page says so at the top, with the name of the source they were made for. Add that source under **Data
sources**, pick it in the notice, and press **Use for N mappings**. Data that was already loaded stays.

## 11. Work together with Git

Press **Git** in the top bar. The app uses the Git installed on your computer and its sign-in. If your SSH key has a
passphrase, the app asks for it when signing in fails. It keeps it until the app closes and never saves it;
**Settings → Forget** clears it at once.

**A folder inside WSL, opened by the Windows app:** the app uses the Git of that Linux system, with its name, email
and SSH keys. Git for Windows is not needed for such a folder. The Git button's tooltip then says "Git in WSL".

**Git refuses the folder:** if Git says the folder belongs to another user, the Git window says so and offers
**Trust this folder**.

- **Join:** give the address of a repository that already exists (SSH or HTTPS) and press **Clone**. In the
  desktop app, **Choose…** picks the folder on your computer it is put in; it gets a folder of its own name
  there, as with `git clone`. It opens as a new workspace named after the repository.
- **Open:** **Open folder…** opens a repository that is already on your computer as a workspace. It stays where it
  is, and its branch and history show at once.
- **Start:** **Start tracking** puts the files of the current workspace under Git. Give the address of an empty
  repository to share them, now or later under **Settings**. Nothing is uploaded until you commit and push.
- **Your name:** the first time, give your name and email under **Settings**. They are written on your commits.
- **Commit:** saved edits appear under **Changed here since the last commit**, file by file and term by term.
  **Compare** shows a term as the last commit has it and as it is now, side by side. **Revert** puts one term
  back; **Revert file** the whole file. Tick the files and terms that go in, say what you changed, press
  **Commit**. Terms you leave unticked stay as changes that are not committed yet.
- **Push** sends your commits to the shared repository. **Pull** brings in what others pushed.
- **Check for changes** looks at the shared repository. What others changed is listed under **From others, not
  here yet**, with the terms, before you pull.
- Changes to different terms merge by themselves. If you and someone else changed the same lines, the pull
  changes nothing and names the file; resolve that with your Git tool.
- The **Git** button shows the branch and what is waiting: ● changed files, ↑ commits to push, ↓ commits to pull.

**History** draws the commits as a graph: each line of work has its own column, and lines join where branches
were merged. Branch names and tags sit on the commits they point to. **All branches** shows the other branches
too. It lists every commit of the branch. Click one to see the files and terms it changed. Click a term to
see its own history: each commit that changed it, with what it said before and after.

**Branches** lists the branches. **Switch** goes to another one; commit or save your changes first. **Create and
switch** starts a new branch from where you are. Branches that others made are listed under the shared repository.

Saved data sources, passwords and loaded data are never put in the repository.

**The top bar** shows how many commits wait to be pushed and pulled, when the shared repository was last looked
at, and the next step. **Fetch** looks what others pushed without changing anything. **Pull** brings it in.
**Push** sends your commits. **Sync** pulls, then pushes. Under the list of changes, **Commit and push** does both.

**Merge and rebase.** Under **Branches**, **Merge into …** brings another branch into the one you are on.
**Rebase onto** puts your commits on top of the other branch, as one straight line; commits that are already in the
shared repository are never rebased. **Settings → When pulling** chooses whether Pull merges or rebases.

**When both sides changed the same thing**, the app stops and shows your version and theirs side by side. Choose
**Mine** or **Theirs** for each term, then **Finish merge** or **Continue**. Terms only one side changed go together
by themselves. Files that are not Turtle are taken from one side as a whole, and **Whole file instead** does the same
for a Turtle file. A rebase asks at each of your commits that clashes. **Abort** puts everything back as it was before
you started. Until you finish or abort, the other Git actions wait.

## Vocabulary

The **Vocabulary** stage holds the words your organisation uses, before anyone models them. Each term has a name, a
definition, other names, a source and a status: draft, reviewed or approved. The terms are kept as SKOS in
`vocabulary.ttl` in the workspace, an ordinary Turtle file that Git carries like the others. The address for terms is
set with the first term and stays as it is.

### Several vocabulary files

A workspace can have several vocabulary files, each under a name you choose. The first time, the Vocabulary page
asks for that name before anything else (**Name your vocabulary file**); the app does not pick one for you.

- **Vocabulary file** at the top of the Vocabulary and Taxonomy pages names the file being worked on. Choose another
  one there. **+ New** beside it makes a new vocabulary file under the name you type. The app remembers the one you worked on last.
- Everything on the two pages belongs to that file: the terms, the tree, import, export, **Add to ontology…**,
  Publish.
- **Import…** has the same choice at its top (**Terms go to**), and so has the write bar of a draft (**Vocabulary
  file**): pick a file that is there, or name a new one.
- **More → Rename this vocabulary file…** and **Delete this vocabulary file…** change the file itself. A deleted file
  is moved to the trash folder of the workspace.
- A vocabulary file is an ordinary file of the workspace and travels with Git. One that comes from a colleague is
  offered in the list by itself.
- The **Files** panel has two tabs, **Ontology** and **Vocabulary**, each with its count. A vocabulary file shows a
  **vocabulary** tag and its path. It has no tick box, because it is not opened in the graph; a click opens it on the
  Vocabulary page.

- **+ Term** adds one term. Pick a term in the list to change it on the right.
- **Import…** reads a spreadsheet (CSV or Excel, one term per row; you say which column holds what), a SKOS file, or
  text with one term per line such as "Overdue fee: a charge for returning an item late". You see what would come in
  first. A term that is already there is skipped. Imported terms are drafts.
- **More ▾ → Find duplicates** lists terms that look like one term: the same name, a name that is another term's other name,
  or names that differ by a letter or two. Choose the one to keep; the others become its other names.

**The list** is a table: name, definition, source and status.

- Click a column heading to sort by it; click again for the other direction.
- The list shows 50 terms a page; choose 100 or 200 at the bottom, where you also move between pages.
- The search field in the top bar searches the vocabulary while you are in this stage: names, definitions, other names and sources. Press `/` to go to it, Escape to clear it. In the other stages it searches the ontology.
- Pick a term to open it beside the table; the × closes it and gives the table the whole width again.
- The chips filter by status, and by **No definition**, **Suggested** and **Possible duplicate**. With more than one
  source, a list of sources filters by source. **Show all** clears every filter.
- Double-click a definition, or press F2 on a row, to change it where it stands. Enter saves, Escape leaves it.
- Arrow keys move through the list, Space ticks a row, Enter goes to the definition on the right.

**Several terms at once:** tick them, or tick the box in the heading for the whole page; **Select all that match**
takes every page. Then mark them draft, reviewed or approved, merge them into one term, or delete them.

**Export…** writes the vocabulary to a file, downloaded or saved in a folder you choose:

- **Excel workbook**: every term on a row (name, definition, other names, source, status, who set it and when), and
  beside it the class or property of the ontology that carries the same name, with its address and file. The
  sheet **Open items** lists terms without a definition, possible duplicates and terms not yet reviewed. The sheet
  **Trees** shows the taxonomy, each tree from its top down. Where a term was added to an ontology by the app, the
  ontology columns name the class made from it.
- **CSV**: the same rows as plain text. **SKOS (Turtle)**: the vocabulary as it is kept.
- All terms, what the table shows at the moment (its tab, filters and search), or the ticked terms.

The workbook can **come back**. Change names, definitions, other names, sources or statuses in Excel, add rows for new
terms, and choose the workbook in **Import…**. The app shows each change, old beside new, ticked; nothing is applied
until you press **Apply**. A row is known by its Address, so a term that was renamed is still the same term. The
status rules hold here too: a row that cannot be applied is named with its reason, and the others still go in.

The ontology columns are for reading. Until terms are added to an ontology by the app, a term and a class are tied
only by carrying the same name, and the column **Linked by** says so.

**Status** has conditions:

| Status | Meaning | Needs |
|---|---|---|
| Draft | collected, not checked | nothing |
| Reviewed | someone checked the name and the definition | a definition |
| Approved | agreed | a definition, and not looking like another term |

- A term that does not meet the conditions is left as it is, and the message says how many and why.
- Changing the name or the definition of an approved term makes it reviewed again.
- Who set the status, and when, is kept with the term (the name is the one Git knows) and shows under **Status**.

## Taxonomy

The **Taxonomy** stage arranges the terms of the vocabulary from broad to narrow: "Overdue fee" under "Fee". Each
term has at most one broader term. The tree is kept in the same `vocabulary.ttl`, as standard SKOS.

Vocabulary and Taxonomy are **two views of the same terms**: a list and a tree. A switch at the top of both pages
(**List** | **Tree**) goes from one to the other. In the list, a small mark beside a name says what the term stands
under; the filter **Not in the tree** shows the terms that still need a place.

The page shows the trees on the left as a diagram: each term is a box, lines join a term to its narrower terms,
broad terms stand on the left and narrower ones to the right. On the right are the term you picked and the terms
**not placed yet**.

| To do this | Do this |
|---|---|
| Place a term | Drag it onto the term it belongs under, or pick it and press **Place under…** |
| Start a tree | Place a term under one that is not placed yet: that one becomes the top of a tree |
| Move a term with all below it | Drag it, or pick it and press **Move…** |
| Move a term to the top | Drop it on the heading **Trees**, or press **Move to the top** |
| Take a term out of its tree | Drop it on the heading **Not placed yet** |
| Open or fold a branch | Click a folded box to open it; the count with the arrow at the end of a box folds or opens it; **Open all** / **Fold all** at the top |
| See more or less of the diagram | **Fit** makes the whole width fit; **−** and **+** make it smaller or larger; drag the empty part to move the view; **Full screen** lets the diagram fill the window (Esc goes back) |
| Pick where a term goes from a list | Double-click its box, or pick it and press **Move…** on the right |
| Find a term | The search field in the top bar; the trees narrow to what fits |
| Work with the keyboard | Up and down between terms, right opens, left folds or goes up, Enter moves |

A term cannot go under itself or under one of its own narrower terms; such a move is refused. Deleting a term moves
its narrower terms up to where it stood.

**Proposals.** The app proposes where terms could belong, and places nothing by itself:

- **A document says so**: when the terms were read from a document, it said what each is a kind of ("an overdue
  notice is a letter that …").
- **The name says so**: the name ends with the name of another term ("Overdue fee" under "Fee", "Zettelkatalog"
  under "Katalog") or opens with it before a small word ("Holder of a pass" under "Holder").

**Proposals** at the top lists them. Tick what is right and press **Place**; **Not this** turns a proposal down so
that it does not come back.

In **Vocabulary**, a term's panel shows its broader term, with a way to its place in the tree. A SKOS file that is
imported brings its tree along.

**Export.** One export holds both the terms and their trees; **Export…** stands on both pages.

- Exporting only some terms: **With their broader terms** (ticked by default) takes the terms above them along, so
  that no term stands under one that is missing. The sheet **Trees** shows the trees of the terms in the file.
- **SKOS (Turtle)** is written for other tools: the chosen terms, each tree also said from the top down, and the top
  of every tree named. The file in the workspace is not changed by this.
- In the Excel workbook, **Broader term** can be changed or emptied. When the workbook is imported again, the move
  is shown like any other change and applied when you confirm; a move that would close a ring is refused.

### From the vocabulary to an ontology

**Add to ontology…** (on both pages) turns terms into the start of an ontology an ontologist can work on.

The window has the terms on the left and, on the right, **what will be written**: the classes as they will stand
under each other, the properties, and the single things. The panel changes with every tick.

1. **Which terms:** the approved ones by default; or the ticked ones, or all.
2. **The terms as the tree** (or **By name**): each term stands under its broader term, as on the Taxonomy page.
3. **What each term becomes:** a class (a kind of thing), a property with a value (a date, a number, a name), a
   property to another thing, or one single thing. The app proposes one: a class, unless the definition opens with
   "the date on which", "the number of" and the like, or the name ends in "date", "number", "amount".
4. **"is a kind of → subclass":** where a term stands under another and both become classes, the tick decides
   whether it becomes a subclass. Leave it ticked when every overdue fee is a fee. Untick it when the term only
   belongs to the other, as a reading room belongs to a library: as a subclass that would be wrong. The panel then
   shows it at the top, marked "not under Library".
5. **Properties and single things:** a property with a value says what it is **of** (a class) and its **value**
   (text, number, whole number, date, date and time, yes or no). A property to another thing says **from** which
   class **to** which. A single thing says which class it is **one of**. Each may be left open.
6. **The summary line** counts classes, properties, single things and subclass links. Beside it, the points to look
   at: names that are already a class in another file, terms without a definition, terms not approved. A click on
   one shows only those terms.
7. **Where:** a new file (name and address), or an ontology file of the workspace that can be changed.

The vocabulary only knows that one term stands under another. Other relationships between classes come from the
properties set here, or are added later in the Ontology stage.

**Add** writes ordinary OWL: the name as label, the definition, the other names, the class above it, and a link
back to the term. **Open it in Ontology** shows the result. A term that has its class is left alone, so the step can
be run again as the vocabulary grows. The export then names the class made from each term.

A file with unsaved changes is not written to: save or discard them first.

## Publish

**Publish** makes one zip file with your vocabulary, ontology, mappings and a documentation page.

1. Give a **version** (the next one is proposed) and, if you like, a few words of notes.
2. Press **Download package**.

**In the package** shows what goes in. Untick what you do not want.

- **Documentation page**: terms, trees, classes and properties, with a search field. One file that opens in any browser without OntoDesk. **Preview** shows it without publishing.
- **Vocabulary**: as SKOS (`vocabulary.ttl`) and as an Excel workbook.
- **Ontology**: the files as they are saved. **Choose** picks single files.
- **Mappings**: as R2RML.
- **Loaded data**: as Turtle. Not ticked at the start, because it can be large.

If other stages still have something open (draft terms, missing definitions, issues from Check, files not committed), one line says so. **Show** lists the points, each with **Open**. You can publish anyway.

**More options**: mark the version in Git with a tag (needs everything committed), or save the package into a folder on your own computer.

**Published before** lists every version with date, notes and what it held. The list is kept in the workspace (`.ontodesk/published.json`).

The package also holds `README.txt` and `manifest.json`, which name the version, the date, the notes and every file.

## Draft a base ontology from documents

The **Draft** page (under Home) makes a first ontology out of unstructured files, for you to correct and build on.
The page says so in a red line: it needs a strong model, because a small or weak one drafts a poor ontology.
When a finished draft is poorer than it should be because of the model, a red line above the draft says so and
names what the model left unanswered (for example, no usable answer for many of the phrases, or nothing on how the
kinds are connected), with a link to change the model.
A slow model does not end a draft: a request that is not answered within ten minutes is asked again in smaller
pieces, and what is too slow even then is left out and named; the draft is made from the rest.
It needs the assistant, because telling a concept of your field from mere wording is a judgement about meaning.

1. **Choose the documents**: PDF, Word, PowerPoint, Excel, CSV, web pages, text, or a zip of them. Mails, reports and
   slides are fine; the head, greeting and signature of a mail are left out. This is the only required step.
2. **Guide the model, if you like.** Two cards, both optional:
   - **What it is about**: a sentence or two. Left empty, the model works it out from the documents.
   - **Questions it should answer** (competency questions): one per line, typed or pasted, or taken from an Excel or
     CSV file with one question per row (a window shows the form before you choose the file, and offers a sample sheet). A question that asks several things is split into its simple parts, and
     the draft gets a kind and a relation for every part, also where the documents seldom name it.
3. **Draft the ontology.** The page shows the steps as they pass: reading, the kinds of thing, the concepts, the
   tree, the relations, the questions. You can work on other pages meanwhile; the dot beside **Draft** shows it runs.
4. **Review the draft.** On the left each kind lists its concepts as a tree, each with its meaning and whether that
   is **from the document** or **drafted** by the model. Click a concept: on the right stand the sentences it rests
   on, and there you change its name or meaning or move it to another kind or under another concept. Untick what is
   wrong. Kinds can be renamed or unticked as a whole. The relations stand at the end, each with its sentence, or
   with the question that needs it where no sentence shows it. With questions, a strip above the tree says for the
   whole draft which are covered, part by part, and what is missing ("no concept for supplier"). A kind that only
   the questions call for stays in the draft while it is still empty. After your changes, **Check again** recounts.
   Every row carries a small tag for what it becomes in the file: **Class**, **Individual** or **Object property**
   (with its domain and range). A name that stands for one particular thing, such as a case or report number, is
   marked **Individual** and left unticked; tick it to write it as an individual of its kind, or change "Written
   as" on the right. **Preview Turtle** shows the file before anything is written.
   **Close gaps**, on the questions strip, asks the model what is missing for the open parts. It proposes kinds
   (also Person or Role where a question asks for people), relations and **attributes** (a date, a number, a status,
   a text). They come in ticked and marked "proposed", each with the question it is for; untick what you do not
   want. The cover is then counted again. A question that asks what is absent, or for a judgement, stays open.
5. **Write.** One button writes a new ontology file: the kinds as top classes, the concepts as classes under them,
   the relations as properties between the kinds, the attributes as datatype properties, each with its definition and source. With the tick beside
   it, the kinds and concepts are added to a vocabulary too, with their tree: **Vocabulary file** says which one, a
   file that is there or a new one under a name you type.
   After that the Draft page is empty again: the result is in the file, the vocabulary and the taxonomy, and the
   questions go on under **Competency questions**, as the questions of the new file.

A phrase whose meaning cannot be stated is left out: the draft is meant to be short and right, not complete. Meanings
marked **drafted** should be checked. Nothing is written before you press **Write**.

## Competency questions: can the ontology answer them?

The **Competency questions** page (**Competency** in the list on the left) checks questions against an ontology
file. Every file has its own questions and its own result. It needs the assistant.

1. **The file**: open an ontology file in the **Files** panel. With several files open, each has a tab with its
   score. The vocabulary is no ontology and is not shown.
2. **The questions** stand on the left, one line each, with a mark for where they stand. Type a new one at the
   bottom and press Enter. A click on a question shows it in full on the right, where it can be changed or removed.
   They are kept with the workspace.
   - **Import from Excel…** first shows the form the app reads: column A, the heading "Question", one question per
     row. From there, **Choose the file…**, or **Get the sample Excel** to fill in. CSV with the same column works too.
   - A file without questions can copy those of another file, or take those of the open draft.
   - **Export…** gives each question with where it stands, how it is answered and what is missing, and under it one
     row per part, as Excel or CSV: as a download or into a folder you name. With several files open, Excel has
     one sheet per file and CSV a first column that names the file. The questions strip of a draft has the same
     **Export…**.
3. **Check the questions.** A question that asks several things is split into simple parts. On the right each part
   says **answered**, with the relations and attributes that answer it as small boxes
   (`Defect has cause → Cause`), or **missing**, with what is lacking ("no class for supplier"). A question counts
   as answered when all its parts are.
4. **Close gaps.** A part that is missing has **Suggest what to add…**: the model proposes the classes, relations
   or attributes that would answer it. **Close N gaps…** at the top does this for all open parts at once. You see
   the proposals, untick what you do not want and may change names; **Add to the ontology** writes the rest into the
   file, each with a note saying which question it was proposed for, and the questions are checked again. A question
   that asks for a judgement, or for what is absent, gets no proposal.
5. After changing the ontology or the questions, press **Check again**. A check that no longer fits is marked as out
   of date.

The check reads the classes, relations and attributes of the file. It does not run the questions against data.

### Clear the draft and start fresh

**Clear all…** on the Draft page takes out the draft with its documents, the ontology files written from a draft, and
the terms a draft added to the vocabulary, with their places in the taxonomy. The last two can be unticked. Terms
and files you made yourself stay. The files and a copy of the vocabulary go to `.ontodesk/trash` in the workspace.
The next draft writes a new file.

### Clean up a vocabulary

**More ▾ → Clean up with the model…** on the Vocabulary page lets the model go through the terms that are there. It lists the ones that are
no concept of the field, each with a short reason; untick what you want to keep and remove the rest.

### Clear all

**Clear all…** (under **More ▾** on the Vocabulary page, and on the Taxonomy page) takes every term out, and with the terms the trees. A copy of
the vocabulary is put in the workspace's trash folder first. Classes already made from terms stay in their files.

## Assistant

The **Assistant** button in the top bar switches on a language model that helps where reading is needed. It is off
until you switch it on, and the app works fully without it. It only suggests: nothing is added until you accept it.

**Which model?** A service often offers many models, and not every one does this job: some are made for pictures,
some only turn text into numbers, some are slow. **Find a model that works** asks each model that could do the job
one small question and lists them: which answer well, which answer in the wrong form, and how fast. **Use** takes
one. **Test** asks the chosen model the same kind of question.

The line at the top of the window says which service is in use, with its model, or why the chosen one is not ready.
The services are listed on the left: the one in use is marked **In use**, and others you have entered a key or a model
for are marked **set up**. Choosing a service switches to it.

- **On this computer** uses a model service on your own computer (the usual one is Ollama; install it, or in Docker
  start the optional service with `docker compose --profile assistant up -d`). Nothing leaves the computer. The app
  shows how much memory the computer has and which size of model fits, lists the models the service has, and can have
  it download another. Without a graphics card, expect about a minute for a sheet and a few minutes for a document.
- **Anthropic**, **OpenAI** and **Google** use that company's service with your own key. Paste the key, press
  **Save**, and pick a model from the list the service offers (any name can also be typed).
- **Gateway** uses an address you give that speaks the OpenAI chat format: a gateway your organisation runs, LiteLLM,
  OpenRouter or Azure. Give the address (it usually ends in `/v1`), the key, and how the gateway takes the key.
- With any of these four, the text the assistant reads (column names with a few values, sentences of documents, your
  terms and the note about your organisation) is sent to that service. The screen says so, and the button in the top
  bar is marked **outside**. Use them only for content you may share with that service.
- **The key** is kept in a file on this computer that only you can read, outside the workspace, so it never reaches
  Git. It is not shown again; **Forget the key** removes it. The file is not encrypted. In Docker the key can be
  given as `ONTODESK_LLM_KEY` instead of being typed. Each service keeps its own key and model.
- **Test** asks the model one small question, which shows whether the key and the model work.
- **About your organisation** is a short note (a few sentences and your abbreviations) that is given to the model
  with every question. It is what keeps the model from guessing.

### Reading a document for terms

In **Vocabulary → Import…** choose a PDF, Word or PowerPoint file. Most of the reading is done on your computer,
before any model is asked:

1. **The file is read with its structure**: headings, paragraphs, lists, tables (with or without lines around the
   cells), bold and italic text, and for a PDF the page of each piece. Columns are read one after the other, and
   page headers, footers and page numbers are left out. **Scanned pages and pictures** with text in them are read
   too, on this computer; they take a few seconds each, and what comes from them is marked "read from a scan" or
   "read from a picture" so you can check the spelling.
2. **The grammar is read**, in English and German: which words are nouns and what belongs to them. That gives the
   phrases of the document ("overdue fee", "gebende Zweigstelle"), counted under their base form, so a singular
   and its plural are one phrase.
3. **Definitions the document gives itself are taken as they stand**: "X means …", "X is a … that …", "Unter X
   versteht man …", a line "X: …", a table of terms and meanings, a name in quotes such as (the "Supplier").
   Other names come from an abbreviation with its long form and from "also known as" / "auch … genannt".
4. **Each phrase gets a score**: how often it stands for itself and not only inside a longer phrase, how unusual
   its words are in ordinary language, and where it stands (a heading, bold, a table header, a definition). Names of
   organisations, places and people are left out.

In the Import window, drop the file or click to choose it, pick how to read it, and press **Read**.

**On this computer** stops there: you get the terms the document defines, with their definitions, and the likely
phrases without one. **With the assistant** then asks the model about the phrases the document does not define. It
says whether a phrase is a term and what it means.

- Read with an outside service, a document is given to the model as text, once: a short one whole, a long one in
  parts. The model then also names terms that stand in the text and that the list lacks. This holds for several
  files read together too.
- A sheet, or a model on this computer: the model gets the phrases a group at a time, each with one or two
  sentences or cells it stands in, never the text or the rows.
- The terms the document defines itself are never sent.

The result is a list to go through:

- **from the document** marks a definition in the document's own words; **drafted** one the assistant wrote. Check
  drafted ones. The app compares the words with the text itself; it does not take the model's word for it.
- **named by the assistant** marks a term the model added. It stands in the document as written, and is not ticked.
- **Left out by the assistant**, folded at the end of the list, holds the phrases it did not take for terms. Tick
  one to bring it back.
- The line under each term opens the **evidence**: the sentences it stands in, with page and section, and why it
  was picked. "a kind of …" shows what the document says it is a kind of.
- The likely terms are ticked. **Tick: all / the likely ones / only those the document defines / none** sets the
  ticks at once.
- Each row shows its **relevance** (three bars and a number) and **how often** the phrase stands in the text. The
  relevance says how strongly the app takes the phrase for a term: how often it stands for itself, how unusual its
  words are, and where it stands. **Sort** orders the list by relevance, by use, or by name.
- **New**, **Already there under another name** (add the name to the existing term, or keep them apart), and **Same
  name, another meaning** say how each compares with your vocabulary.

Change what is wrong and press **Add**. Added terms are drafts; what was not in the document's own words is marked
**suggested** until you review it. The source of each term is the file, with its page.

**Presentations** are read slide by slide in the order things stand on the slide, with the speaker's notes and the
words of diagrams and charts; footers and slide numbers are left out, and what comes from a hidden slide says so.

**Sheets** (Excel, CSV) are read for what they are made of. Every visible sheet of a workbook is read, and a title
above the heading row does not throw the columns off.

- **A glossary** (a column of names beside one of meanings), chosen by itself, opens a view where you say which
  column holds what.
- **A form** (labels beside what was filled in): the labels are offered as terms; what was filled in is not taken
  for a definition.
- **Any other sheet**: its headings are offered as terms; a column of descriptions is read like a text, cell by
  cell; a column that repeats a few values (a status, a type) gives each value as a term, as a kind of what the
  column is called. A column of people is left out.
- The evidence of a term names the sheet, the column and the row.
- Every row and column is looked at. Only a very long column of descriptions is sampled (5,000 cells, spread from
  the first row to the last); when that happens, or when a sheet is larger than the app reads, the list of files
  and the review say so.

### Several documents at once

Choose or drop several files (documents, presentations, sheets) in the Import window and press **Read**. The window closes and the reading goes on
in the background while you work anywhere in the app.

- A **chip in the top bar** shows how far it is: "Reading 2 of 5 · 40%". Click it for the list of files, where you
  can stop the reading, take a waiting file out, or add more files.
- While the model is asked, the window shows how many questions are back and how long the next answer has been
  awaited. If nothing comes for two minutes it says so; **Stop** loses nothing, because the files are read already.
- **Review N terms so far** opens what the documents define and what the model has answered up to now. What you add
  stays added; the rest follows.
- When it is done the chip reads "**N terms to review**". Click it for one list for the whole batch. A term found
  in several files is one row; its evidence names each file, and where two documents define it differently both
  definitions are shown, with **use this** beside the other one.
- The list can be narrowed to one file. What you add leaves the list; the rest waits, also after the app is closed.
- A phrase that is too faint in each file alone is offered when several files use it and together carry it. It comes
  without a tick and says in how many files it stands.
- A file that was read before (the same content) is not read again.
- **A zip of documents** is taken as the files in it: every PDF, Word, PowerPoint, Excel, CSV, web page and text
  file, in whatever folder it lies, and from a zip inside the zip (two levels deep). As soon as the zip is chosen the
  window says how many documents it holds and lists the files left out with the reason. A term's evidence names the
  file with its folder. A zip may be up to 500 MB and each file in it up to 20 MB; a zip with a password is refused.
- Up to 200 files are read in one go.
- Closing the app stops a reading. Files that were finished are kept; **Read the rest** takes up the others.

## 12. Keep things safe

- Turn **Read-only** on in the toolbar when you only want to look. Any attempt to change something then
  reminds you to turn it off.
- Your actual ontology files change only when you press **Export**.
