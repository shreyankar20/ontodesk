# Changelog

## 2.6.0

- **Taxonomy as a diagram**: the trees are drawn as boxes joined by lines, broad terms on the left and narrower ones to the right. Branches fold; the view zooms, fits the width and can be dragged. Dragging a term onto another, the keys and the search work as before.
- **Close gaps on the Competency page**: for a part of a question that is not answered, the model proposes the classes, relations or attributes to add, for one part or for all open parts; what you keep is written into the ontology file, and the questions are checked again.
- **A weak draft says so**: when a draft is poorer than it should be because of the model, a red line names what the model left unanswered and offers to change the model.
- **A slow model no longer ends a draft**: a request the model does not answer in time is asked again in smaller pieces; what is too slow even then is left out and named, and the draft is made from the rest. Before, one late answer lost the whole draft.
- **Several vocabulary files**: a workspace can have more than one vocabulary, each a file under a name you choose. The file being worked on is picked at the top of Vocabulary and Taxonomy; import and the write bar of a draft let you pick a file or name a new one. A vocabulary file can be renamed or deleted from the More menu.
- **Check page in two panes**: the line at the top names the file being checked and how it stands. On the left the checks that found something, Shapes and Reasoner; on the right the chosen one in full, with how to fix it and its findings. With several files open, a tab per file.
- **Check page, details**: a file with only info findings says "No errors or warnings" instead of "Clean"; findings about terms no open file defines stand under **Not defined in an open file**; Checks, Shapes and Reasoner each have their own button to run again.
- **Files panel in two tabs**: **Ontology** and **Vocabulary**, each with its count. A vocabulary file opens on the Vocabulary page.
- **Draft page**: a red line says a draft needs a strong model; questions are typed one per cell; before a questions file is chosen, a window shows the form the Excel has to have and offers a sample.
- **How a draft is made** is written down in `docs/DRAFT_PIPELINE.md`: what the rules do, what the model is asked, and what is checked afterwards.

## 2.5.0

- **The Files panel is the file switcher of every page.** Ontology shows the open files together. Check, Competency questions, Mapping and Data show what belongs to them: with several files open, one section or tab per file. Opening a file from one of these pages leaves the page showing.
- **Competency questions per file**: every ontology file has its own questions and its own result. The page has two panes: the questions on the left, the chosen question in full on the right, part by part, with the answer as small boxes (`Defect has cause → Cause`) and what is missing. A file can copy the questions of another. Export gives one sheet per open file. Questions kept before go to the file they were checked against.
- **Check per file**: with several files open, each file has a tab with its count; Checks and Shapes show the findings of that file.
- **Mapping and Data per file**: mappings and loaded data stand under the file that defines their class; those of no open file stand closed under "Other files".

## 2.4.0

- **A base ontology drafted from documents**, on a page of its own (**Draft**, under Home): choose files or a zip. The model names the kinds of thing the field is about, tells real concepts from mere wording, gives each concept a meaning (the document's own words where it has them), arranges them, and proposes relations between the kinds. You see the draft with the sentence behind every item, take out what is wrong, and one button writes an ordinary ontology file and, if wanted, the same concepts as terms with their tree. A sentence about the field and competency questions can guide the model; both are optional. A question that asks several things is split into parts, every part gets its kind and relation, and the review shows the cover part by part, with **Check again** after changes.
- **Questions the ontology should answer**: with a draft you can give competency questions, typed, pasted, or taken from an Excel or CSV file (one per row). The model chooses the kinds and relations so that the questions can be answered; a relation may rest on a question where no sentence shows it. The review lists each question as covered, with what answers it, or not covered, with what is missing. The questions are kept in the written file.
- **Competency questions**: a page of its own, one row per question. A sample Excel shows the form to fill in, and the questions go out with their result as Excel or CSV. Tick the ontology files, give the questions, and the model says part by part which the classes and relations can answer and what is missing. Works on any ontology, and is kept with the workspace.
- **Close gaps**: for questions the draft cannot answer yet, the model proposes the missing kinds (people and roles too, where asked for), relations and attributes; you keep or untick them. Attributes are written as datatype properties.
- **The draft shows its OWL types**: each row is tagged Class, Individual or Object property; a case or report number becomes an individual instead of a class; **Preview Turtle** shows the file before it is written.
- **A written draft clears itself**: after Write the Draft page is empty again; what it made is in the file, the vocabulary and the taxonomy, and its questions go on under Competency questions.
- **Where a file is**: files and the vocabulary show their full path; a click copies it, and **Open folder** opens the file manager with the file selected. When the app runs inside WSL the path is given the way Windows Explorer takes it.
- **Light and dark**: a button in the top bar switches between them and remembers the choice.
- **Clear the draft**: one action on the Draft page takes out the draft, the ontology files written from it and the terms it added to the vocabulary and taxonomy. What you made yourself stays; copies go to the workspace's trash.
- **Clean up a vocabulary**: the model goes through the terms that are there and lists those that are no concept of the field, with the reason; you decide which go.
- **Clear all**: one action on the Vocabulary and Taxonomy pages takes every term and tree out. A copy of the vocabulary is kept in the workspace's trash.
- **Find a model that works**: under Assistant, the models of the service that could do the job are each asked one small question; the list shows which answer well and how fast. **Test** now asks a real question in the form the app uses.
- **Mails are read for their content only**: the head of a mail, the greeting, the closing words with name, title, telephone and address, and the confidentiality note are left out before terms are looked for. Of the subject line, the subject stays.
- A class no longer shows the term it was made from as a node of its own in the graph.
- **While the model is asked, you see what is happening**: how many questions are back, and how long the next answer has been awaited. After two minutes without an answer, or when the service says it is busy, the window says so plainly and that stopping loses nothing.
- **Answered terms can be reviewed at once**: what the documents define and what the model has answered so far is ready while the rest is still out. What you add in between stays added and does not come back.

## 2.3.0

- **Several files speak for a term together**: when several files are read in one go (also from a zip), a phrase that is too faint in each file alone is offered when the files together carry it. Such terms come without a tick and say in how many files they stand.
- **Fewer wrong proposals when reading documents**: left out are the names of places and people, dates and counts, web addresses, file names and program names; an English word that only occurs inside longer terms ("infrastructure" beside "cloud infrastructure"); labels that do not read as a name (a sentence in bold, a line of running text taken for a table row, "It", "They"); and, in a section of definitions, the ordinary phrases of the definitions themselves. On the test documents, right proposals rose from 67% to 71% (working set) and from 72% to 77% (set kept aside), with as many terms found as before.
- In Markdown, code such as a call or a file name is not read as text.
- Three more kinds of English phrases are recognised: a noun with an -ing word ("load balancing"), a describing word that keeps coming back with its noun ("general ledger", "main entry"), and "term" after a noun ("renewal term").
- **Markdown files are read properly**: a link is read as its text, not its address; pictures, footnote marks and raised marks such as "[12]" are left out; `|` tables are read as tables; headings underlined with `===` or `---`, list entries that run over several lines, quotations and italics at the start of a paragraph are understood; code blocks and the settings at the top of a file are not read. On the test documents converted to Markdown, terms found rose from 59% to 69% and right proposals from 43% to 57%, level with the same content as a web page.
- **A zip of documents can be read for terms**: choose or drop a `.zip` in **Vocabulary → Import…**. Every readable file in it is taken, in whatever folder it lies and also from a zip inside the zip. The window says how many documents it holds and which files are left out, before anything is read. Each term names the file and folder it came from. Up to 200 files are read in one go (before: 30); a zip may be up to 500 MB.
- **The graph keeps its layout**: a file opens in the shape it was left in, at once, without computing a layout again. Nodes you drag stay where you put them. **View → Arrange again** computes a new layout.
- **Stepping from a term to its neighbour keeps the group together**: the first term's other neighbours stay lit and now stay beside it. Before, they went back to their own places, which in a large graph left long lines across the picture.
- **Smooth motion in the graph**: the view glides to a selected term and its neighbours travel to their ring instead of jumping. Each frame is timed; where the graph or the computer is too slow for that, the move finishes at once and that view moves without animation.
- **Git is faster, most of all on Windows**: a refresh of the Git state starts Git 4 times instead of about 18, and asks its questions side by side. The Git button, Home and Publish share one refresh. Switching workspace asks Git once instead of several times.

## 2.2.2

- **Ready-made Docker image**: `docker compose up -d` downloads the app from `ghcr.io/shreyankar20/ontodesk` (Intel/AMD and ARM) and no longer builds it on your computer. `--build` still builds it from the folder.
- **Docker needs no user setting**: the app and Fuseki run as the owner of their folders on the computer, so saving works for every user id and the files stay yours. Before, a user id other than 1000 gave "Permission denied" in the workspace folder.
- Publish: where Git does not know a name and email yet, setting the tag says so plainly.
- Home says "1 day ago", no longer "1 days ago".
- README and the documents describe the current app; Docker is the recommended way to run it.

## 2.2.1

- **Windows app starts after unpacking the zip**: Windows marks unpacked files as "from the internet", and the app stopped with "Failed to resolve Python.Runtime.Loader.Initialize". The app now clears that mark on its own files at start.

## 2.2.0

- **Start screen (desktop app)**: the window opens at once and shows that OntoDesk is starting, with the version. If the start fails, it says why instead of closing.
- The version number shows at the bottom of the list of stages. A click on it opens **About**: version, author, licence and website.
- **The desktop app starts fast**: Windows and Linux now come as a folder (`OntoDesk-Windows.zip`, `OntoDesk-Linux.tar.gz`); unpack it once and start the program in it. Before, the single program file unpacked itself at every start, which a virus scanner could stretch to many minutes.
- **Git for a folder inside WSL (Windows app)**: a workspace on the WSL drive now uses the Git inside that Linux system, with its name, email and SSH keys. Before, Git for Windows refused such a folder and the Git button stayed empty.
- Where Git refuses a folder because it belongs to another user, the Git window says so and offers **Trust this folder**.

## 2.1.0

- **Publish**: one package as a zip file with the vocabulary (SKOS and Excel), the chosen ontology files, the mappings (R2RML), the loaded data if wanted, and a page to read that opens in any browser without the app (terms, trees, classes, properties, search). One line says what the other stages still have open, without blocking. Each package gets a version and notes, is listed under **Published before**, and can mark its commit with a Git tag. On your own computer it can be saved straight into a folder.
- **From the vocabulary to an ontology**: **Add to ontology…** turns terms into classes, properties or single things in an ontology file (a new one, or one of the workspace), with name, definition, other names and a link back to the term. A term's broader term becomes the class above it where it is confirmed as "a kind of". What each term becomes is proposed and can be changed; nothing is written before it is confirmed; the step can be run again. The window shows the terms as their tree and, beside them, what will be written: the class hierarchy, the properties and the single things. A property names the class it belongs to and its kind of value or the class it leads to; a single thing the class it is one of. A summary counts what will be written and points at names already taken elsewhere, missing definitions and terms not approved.
- **Vocabulary and Taxonomy shown as one**: a List | Tree switch at the top of both pages, the broader term beside each name in the list, a filter for terms not in the tree, and the same Export and Add to ontology on both.
- **Export with the tree**: a selection takes its broader terms along; SKOS is written for other tools (tree said both ways, tops named) and honours the selection; a changed Broader term in the Excel workbook comes back as a move.
- **Ranking shown**: each term in the review list carries its relevance and how often it stands in the text, and the list sorts by relevance, by use or by name.
- **Taxonomy**: the terms of the vocabulary arranged from broad to narrow, one broader term per term, kept in `vocabulary.ttl` as standard SKOS. Trees to open and fold, terms placed by dragging or with **Place under…**, a search that narrows the trees, and keys for moving about. A term cannot go under itself or its own narrower terms; a deleted term hands its narrower terms up.
- **Proposals for the taxonomy**: where a term could belong, from what a document said it is a kind of and from its name ("Overdue fee" under "Fee", "Zettelkatalog" under "Katalog", "Holder of a pass" under "Holder"). Nothing is placed until it is ticked; a proposal turned down does not come back.
- The term panel in Vocabulary shows the broader term; Home and the list of stages show how many terms are placed and how many proposals wait; the export has the broader term of each term and a sheet **Trees**; an imported SKOS file brings its tree.
- **More definitions taken from documents**: entries of a list of definitions as laws and standards write them (the term in quotes followed by its meaning; "X im Sinne dieses Gesetzes ist …"; "X, for the purposes of this part, means …"), a name in bold followed by a full stop and what it is, a term defined by its kind ("Overdue notices are letters that …"), a term named after its description ("… is called X", "… heißt X", "Als X wird … bezeichnet") and a name in brackets after what it names. A defined term is taken whole, also with "of" or a genitive inside ("Einschränkung der Verarbeitung").
- A definition is also read where a paragraph letter, entry number or footnote number stands before it ("(a) Day pass means …"), where an everyday word is defined with "A room is any …", and where the short form stands in bold with the name ("Software as a Service (SaaS).").
- A numbered list set with a hanging indent is read as a list, no longer as a table.
- **The assistant does more with a document**: an outside model gets the text once (a long document in parts, several files each in their parts), and with it also names terms the list lacks (taken only when the document contains them as written, marked "named by the assistant", not ticked). It copies the document's own definition where there is one; the app checks the words against the text and marks a definition "from the document" or "drafted" accordingly. What it leaves out is no longer gone: it stands at the end of the review list in a folded group and can be brought back with a tick.
- **Fewer wrong proposals**: a phrase of three words or more that stands only once is no longer offered by itself, nor is a piece of a longer phrase that never ends it; a hyphenated word counts as one word. In a section of definitions, where every term stands once, this does not apply.
- Lists of sources (References, Further reading, Literatur, Einzelnachweise, See also) are not read for terms. On a web page, navigation, side boxes, footers and citation marks such as "[12]" are left out, and italics set a name apart only where they open a paragraph or a list entry.
- Home page: the pipeline as one connected row, each stage with its figure and what waits there; under it the next thing to do, what else waits, and what happened lately.
- Term finding is measured on public documents in English and German (`tests/eval`), stage by stage, with a baseline that a change has to beat.

## 2.0.0

OntoDesk becomes a pipeline of stages: Vocabulary, Taxonomy, Ontology, Rules, Mapping, Data, Check, Publish.

- **New layout**: the stages down the left, one working area per stage, and **Home**, which shows where each stage stands and what to do next. No stage is required.
- The graph, browser, inspector and source are the **Ontology** stage. Mappings and data sources are the **Mapping** stage. What is loaded and the graph engine are the **Data** stage, with a list of loaded classes. Checks, shapes and the reasoner are the **Check** stage. Files, Git and search stay in the top bar.
- **Vocabulary**: the words your organisation uses, each with a definition, other names, a source and a status (draft, reviewed, approved). Kept as SKOS in `vocabulary.ttl` in the workspace, so Git carries it. Import from a spreadsheet (CSV, Excel), a SKOS file, or glossary text; find the same term under two names and merge; mark many terms at once.
- **Assistant** (off until switched on): a language model on your own computer, or at an address you give, that reads a file and proposes terms with draft definitions. For a sheet it sees the column names and a few values, never the rows; for a document, the phrases that look like terms with a sentence each. Each proposal is compared with the vocabulary (new, already there under another name, same name with another meaning) and waits in a list for you to accept, change or reject. Accepted terms are drafts marked as suggested. The app reads the computer's memory and says which size of model fits; it ships no model. A note about your organisation is given to the model with every question.
- **Documents read for their terms, before any model is asked**: a PDF, Word or PowerPoint file is read with its structure (headings, lists, tables, bold text, pages; two columns in order; page headers and numbers left out), its grammar is read with spaCy in English and German, and the definitions it gives itself are taken as they stand ("X means …", "X is a … that …", "Unter X versteht man …", glossary lines and tables, defined terms in quotes). Other names come from abbreviations and "also known as"; "is a kind of" is kept as a hint. Each phrase is scored by how often it stands for itself, how unusual its words are and where it stands. The assistant, when on, is asked only about phrases the document does not define, each with one or two sentences, and answers by number. The review list shows where each definition comes from and the sentences a term stands in, with page and section. On made-up test documents the share of terms found rose from about 0.3 to 0.8 in English and 0.4 to 1.0 in German.
- **Several documents read in the background**: choose many files, keep working, and follow the progress on a chip in the top bar. One list for the whole batch: a term found in several files is one row with evidence from each, and differing definitions are shown side by side. The list waits until it is dealt with, also after the app is closed.
- **Faster reading, same result**: scanned pages are recognised several at once, questions to an outside model run four at a time, a term is asked about once per batch, a short document is given to the model whole, and a file read before is not read again.
- **Sheets read for what they hold**: every visible sheet of a workbook; the heading row is found under a title; a glossary gives terms with definitions, a form its labels, and a sheet of records its headings, the values of columns of kinds (each a kind of what the column is called), and the terms in columns of free text, with sheet, column and row as evidence. Columns of people are left out. Sheets are read in the background with other files.
- Every row and column of a sheet is looked at (up to 200,000 rows and 200 columns); a very long column of free text is sampled evenly over the sheet, and whatever was not read is said in the list of files and in the review.
- **Presentations read properly**: in the order things stand on the slide, with speaker's notes and the words of diagrams and charts; footers, dates and slide numbers left out; hidden slides marked.
- **Scanned PDFs and pictures are read**: text recognition (RapidOCR, with a model for Latin script so German keeps its umlauts) runs on the computer. A scanned page keeps its layout, so headings, columns and tables are found as on a page of text; pictures inside PDF, Word and PowerPoint files are read where they stand. What comes from a picture says so.
- **PDF layout**: tables without ruling lines are read as tables, also when a cell runs over several lines; any number of columns is read in order.
- New libraries, in Docker and the desktop app alike: pdfplumber, spaCy with an English and a German model, wordfreq, RapidOCR with onnxruntime and opencv.
- **Vocabulary as a table**: columns for name, definition, source and status, each sortable; 50, 100 or 200 terms a page; search over names, definitions and sources; filters for status, source, no definition, suggested and possible duplicate. A definition is changed where it stands (double-click or F2). Arrow keys, Space and Enter work the list. Several terms are marked, merged or deleted at once, across pages.
- Vocabulary page laid out over the whole width: status as tabs, wider columns with a column for other names, definitions on two lines, and the term opening beside the table only when one is picked.
- The search field of the top bar belongs to the stage: in Vocabulary it searches the vocabulary, elsewhere the ontology.
- The list of stages is either open or collapsed to icons; it no longer goes away.
- Icons on Files, Git and Assistant in the top bar. The Assistant window says in one line which service is in use, and marks the services that are set up.
- Import window: a drop area for the file, pasting text folded away, and one choice of how to read (on this computer, or with the assistant) with a single Read button. 
- In a term's panel a status is set with one click. The bar for several terms appears from two ticked rows.
- The Clear window is gone from the Files panel: a file is removed with its Delete button, the earlier versions of a file are dropped from Changes → History, and shared history is Git's. The Files panel says less.
- Status of a term shown as three steps with a button for the next one; Save appears only when something was changed. Pop-up messages are shorter throughout. The Git start window offers Clone, Open and Start as three choices.
- In a workspace that is a Git repository, the toolbar has **Review and save** (with the number of unsaved edits) instead of Changes: the edits are shown before anything is written; export, update and the app's own history are left to Git.
- Mappings whose data source is not set up on this computer (the workspace folder was opened on another computer, or the app was installed again) are named at the top of the Mapping page, with one control that points them all at a source this computer has. Each mapping now remembers the name and kind of its source.
- **Vocabulary export**: an Excel workbook with every term and, beside it, the class or property of the ontology that carries the same name; a sheet of open items; also CSV and SKOS. All terms, what the table shows, or the ticked ones; downloaded or saved in a folder.
- **The workbook comes back**: changed in Excel and imported again, it shows each change old beside new before anything is applied. Rows are known by their address; the status rules hold.
- **Status rules**: reviewed and approved need a definition; approved also needs the term not to look like another one. A term that does not qualify is left as it is, with the reason. Changing an approved term makes it reviewed again. Who set a status and when is kept with the term (`skos:changeNote`).
- Names that differ only in a number are no longer taken for duplicates.
- `docs/TERM_EXTRACTION.md` describes how terms are found in documents.
- **Assistant with an outside service**: Anthropic, OpenAI or Google with your own key, or a gateway (any address that speaks the OpenAI chat format, key as `Authorization: Bearer` or `api-key`). The models are listed from the service. Each service keeps its own key and model; the key stays on the computer, outside the workspace, and can be given to Docker as `ONTODESK_LLM_KEY`. The screens say that text is sent outside, and the top bar marks it.
- Docker: an optional model service (`docker compose --profile assistant up -d`).
- Taxonomy, the rule editor and Publish are not in this version: their pages say what they will do.
- **New look**: Home draws the pipeline as one line of numbered steps, with what is waiting and what happened lately. Each family of stages has its colour (words, model, data, deliver). The stage list is open or collapsed to icons. The Ontology toolbar is one row, with the graph options behind **View**. New type, colours and surfaces in both themes.
- **Graph**: selecting a node puts its neighbours on a ring around it and shows the group, in a file of any size; the neighbours go back to their place when the selection moves on. The view goes straight to its target.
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
