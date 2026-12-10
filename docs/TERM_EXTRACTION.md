# How terms are extracted from documents

This describes what happens between choosing a file in **Vocabulary → Import…** and seeing the list of proposed
terms: for PDF and Word files, presentations, spreadsheets, scans and pictures. It is written for people who work
on the code or need to judge the results.

The design rule: do as much as possible on the computer, with rules and grammar, before a language model is asked.
A model is optional, sees only short pieces, and never decides alone.

## Overview

```mermaid
flowchart TD
    A[File: PDF, Word, PowerPoint, Excel, CSV, HTML, text] --> B[1 Read structure<br/>docs.py, sheets.py]
    B --> C[2 Detect language<br/>nlp.py]
    C --> D[3 Parse grammar with spaCy<br/>termscan.py]
    D --> E[4 Collect noun phrases]
    D --> F[5 Read definitions, other names, kind-of]
    E --> G[6 Score and rank]
    F --> G
    G --> H{Assistant on?}
    H -- no --> J[8 Compare with the vocabulary]
    H -- yes --> I[7 Ask the model about<br/>undefined phrases only<br/>assist_terms.py]
    I --> J
    J --> K[9 Review list]
    K --> L[Accepted terms saved as drafts<br/>vocabulary.ttl]
```

| Step | Module | Library | Uses a model |
|---|---|---|---|
| 1 Read structure | `core/docs.py`, `core/sheets.py`, `core/ocr.py` | `pdfplumber`, `pypdfium2`, `rapidocr-onnxruntime`, `openpyxl`, `pypdf` (fallback), standard library | no |
| 2 Detect language | `core/nlp.py` | none | no |
| 3–6 Grammar, phrases, definitions, score | `core/termscan.py`, `core/nlp.py` | `spaCy`, `wordfreq` | no |
| 7 Judge and define | `core/assist_terms.py`, `core/assistant.py` | none (HTTP) | yes, optional |
| 8 Compare | `core/assist_terms.py` | `difflib`; embeddings from the model service when it has them | optional |
| 9 Review and save | `web/static/js/vocab.js`, `core/vocab.py` | `rdflib` | no |

## 1. Read the structure

`docs.blocks_of(name, data)` turns a file into a list of blocks in reading order:

```python
{"kind": "heading" | "text" | "item" | "table",
 "text": "...", "level": 2, "page": 3,
 "section": "Lending policy › 3 Renewals",
 "strong": ["phrases in bold or italics"],
 "rows": [["cell", ...], ...]}          # tables only
```

**Word (`.docx`).** The file is a zip of XML, read with the standard library.

- Headings come from the paragraph style (`heading 1`, `Überschrift 1`, `Title`), from an outline level, or from a
  style based on one of these. A short paragraph set entirely in bold is treated as a heading.
- Runs marked bold or italic are kept in `strong`.
- Numbered and bulleted paragraphs become `item`.
- Tables keep their rows and cells. Content controls are read through. Footnotes are added at the end.

**PDF.** `pdfplumber` gives each word with its position, size and font name.

- Words on the same baseline form a line; a line's size is the median of its words.
- **Columns:** every empty vertical strip between 10% and 90% of the page width, at least 9 points wide, with at
  least 12% of the words on each side, parts two columns. Any number of columns is read left to right. A line
  that crosses a strip keeps its place. The strips are ignored when the text on one side fills less than 45% of
  its width: that is a table, not running text.
- **Headings:** a line in a font at least 12% larger than the body size (the size most characters have), or a
  short line entirely in bold.
- **Paragraphs:** consecutive lines with a small gap are joined. A word divided at the end of a line is rejoined.
- **Tables with ruling lines** are found by `pdfplumber`; their words are taken out of the running text.
- **Tables without ruling lines:** a line whose words stand in groups kept apart by a wide gap (more than 14
  points, or 1.8 times the letter size) has cells. Three or more such lines whose cells start at the same places
  are a table. A line that only fills a later column continues the cell above it; a last row with only its first
  cell is given back as the line after the table.
- **Page furniture:** a line at the top or bottom edge that repeats on at least half the pages, and page numbers,
  are dropped.
- If the layout cannot be read, `pypdf` gives the plain text per page.

**Scanned pages and pictures (`core/ocr.py`).** Text recognition runs on the computer, with RapidOCR.

- **A scanned page** is a page with fewer than five words of its own. It is drawn at 200 dpi with `pypdfium2`
  and read. Each line of text comes back with its place on the page, so columns, headings, paragraphs and tables
  are found as on a page of text. A numbered short line ("3 Fees") or a line clearly taller than the rest is a
  heading.
- **A picture inside a PDF page, a Word file or a slide** is read the same way when it is at least 160 by 60
  pixels, and its blocks are put where the picture stands. A picture that covers a whole page behind its text is
  skipped, as is one with text of the page already over it. The same picture used twice is read once.
- **The model.** Where text stands is found by the model that comes with the library. The letters are read by a
  model for Latin script (`latin_PP-OCRv5_rec_mobile`), fetched once by `packaging/fetch_ocr.py`: the library's
  own is made for Chinese and English and loses spaces and umlauts in German. The step that guesses whether a
  line is upside down is switched off; it turned good lines into rubbish.
- **Limits per file:** 200 scanned pages and 80 pictures. A line read with less than 50% confidence is dropped.
- Blocks read this way say so in their place: "read from a scan" or "read from a picture". The review list shows
  it with the evidence, as a reminder to check the spelling.

**PowerPoint (`.pptx`).** The file is a zip of XML, read with the standard library, one slide after the other. The
slide number is the page.

- **Order on the slide.** The title comes first. Then everything that stands on the slide is sorted by where it
  stands: in rows of half an inch from the top, and left to right within a row. The order of the boxes in the file,
  which is the order they were drawn in, is used only between boxes at the same place. A box that takes its place
  from the slide layout (the usual body text) comes right after the title. A group is read as one piece, where the
  group stands.
- **Left out:** the footer, the date and the slide number, which are the same on every slide.
- **Text boxes** become list items, with their bold and italic runs kept. **Tables** are read as tables.
- **Diagrams and charts.** A diagram (SmartArt) keeps its words in a part of its own, a chart its title, its series
  names and its category labels. Both are found through the slide's relationships and read; numbers are left out.
  Their blocks say "from a diagram".
- **Speaker's notes** are read after the slide, as running text, marked "speaker's notes". Notes often hold the
  full sentences, and with them the definitions, that the slide itself lacks.
- **Pictures** are read with text recognition, as in a PDF.
- **A hidden slide** is read, and every block from it says "hidden slide", so its terms can be judged for what
  they are: possibly out of date.

**Spreadsheets (`.xlsx`, `.xlsm`, `.csv`, `.tsv`; `core/sheets.py`).** A sheet is turned into the same blocks, so
grammar, scoring, evidence and review are the same as for a document.

- **Every visible sheet** of a workbook is read; hidden sheets are not. Each sheet starts with a heading, its
  name.
- **Every row and column is looked at.** What a column is, and every different value of a column of kinds, comes
  from all rows. The guards against runaway files are 20 sheets, 200,000 rows and 200 columns a sheet.
- **Free text is the one thing that is sampled.** Of a column of sentences every different cell is read, up to
  5,000; of more, 5,000 are taken evenly from the first row to the last, so a sheet sorted by date or status is
  still covered end to end. A vocabulary needs each term once, and the grammar step is what costs time.
- **What was not read is said.** Each sheet carries notes in words ("5,000 of 150,000 different cells of What
  happened, spread over the sheet", "only the first 200 of 260 columns"). They show in the list of files and at
  the top of the review. The same is said of a document longer than two million characters.
- **The separator of a CSV** is the mark (comma, semicolon, tab or bar) that most lines contain. A title line
  above the table has none and so does not decide it.
- **The heading row** is the first row, among the first fifteen that hold anything, in which at least two cells
  and at least 60% of the filled cells are short words, and which has data under at least half of its columns.
  Rows above it are titles and are kept as text.
- Then the sheet is one of three things:

| The sheet is | How it is told | What becomes of it |
|---|---|---|
| a glossary | a column headed term, name, Begriff … beside one headed definition, meaning, description …; or two columns of short names beside sentences | a table of terms and definitions: each row is a term with its definition; the other headings are offered as terms |
| a form | at least 60% of the rows hold exactly a short label and one value beside it, and the labels do not repeat | the labels are offered as terms; a value that is a sentence (25 characters or more) is read as text; other values are not read |
| records | anything else with a heading row | see below |

- **Records, column by column:**

| The column holds | How it is told | What becomes of it |
|---|---|---|
| people | a quarter of its values are e-mail addresses, or its heading says owner, contact, approver, e-mail … | left out entirely, heading included |
| sentences | at least 80% of the values have words, 30 characters or more on average | each different cell is read as a paragraph (up to 5,000 per column, sampled evenly beyond that) |
| kinds | wordy values of at most 40 characters, 2 to 40 different ones, which come back (at most half as many as there are rows) and are not codes | each value is offered as a term, taken as written, and is a kind of what the column is called |
| anything else | numbers, dates, codes, identifiers | only its heading is offered as a term |

- **Where it was found** goes with every block and shows with the evidence: "Requests · What happened · row 12",
  "Requests · values of Request kind", "Check · labels of the form".
- In the Import window a glossary sheet chosen by itself opens the view that asks which column holds what. Any
  other sheet, and any sheet chosen together with other files, is read in the background like a document.

**HTML and plain text.** HTML headings, lists, tables and bold are kept. Navigation, side boxes, footers, forms and
lists of references are left out (by tag, `role`, or a class such as `nav`, `sidebar`, `footer`, `reference`), and so
is a raised mark in square brackets (`[12]`). Italics count like bold only where they open a paragraph or a list
entry, which is how a term is set before its meaning. In plain text, `#` headings, bullets and
`**bold**` are understood, and a line of the form `Term: meaning` stays a block of its own.

**Markdown (`.md`).** Read as what a reader sees. A link is its text, not its address; pictures, footnote marks
and raised marks such as "[12]" are left out. Headings with `#` or underlined with `===` or `---`, list entries
with the lines that continue them, quotations and `|` tables are kept as such. Bold sets a name apart; italics do
so only where they open a paragraph or entry. Code blocks, the settings at the top of the file and the lines that
say where links and notes point are not read.

The section path of each block is the last three headings above it.

**What in a mail is no content.** Before terms are looked for, lines that are no content are left out: the head of
a mail (From, Sent, To; of "Subject: …" the subject itself stays), the greeting, the closing words and what stands
under them (name, title, telephone, address), a quoted "Original message" line, and the note that the mail is
confidential. This applies where a file shows the head of a mail. Lines with an e-mail address or a telephone number
are left out in any file.

## 2. Detect the language

`nlp.language(text)` counts common small words of English and German. Each block longer than 60 characters is
judged by itself; shorter ones take the language of the whole document. A document can mix both languages.

## 3. Parse the grammar

Each block is parsed with spaCy, model `en_core_web_md` or `de_core_news_md`. This gives, per word: its part of
speech, its base form (lemma), its role in the sentence, and named entities.

English headings written in title case are parsed in lower case, because capitals make every word look like a
name.

## 4. Collect noun phrases

Within a sentence, a **run** is a sequence of words that can form a term:

| Language | The noun | What may belong to it |
|---|---|---|
| English | noun or proper noun | adjective; `-ing` or `-ed` form used as a modifier ("lending branch", "lost item") |
| German | noun or proper noun | attributive adjective ("gebende Zweigstelle") |

Rules applied to a run:

- A hyphen or slash between two such words joins them.
- The run ends in its noun; trailing modifiers are cut.
- Leading modifiers that say nothing ("following", "new", "weitere", "jeweilige") are cut.
- Words about words ("term", "Begriff") and stop words are never part of a run.
- Words inside a person's name are skipped.

Every sub-phrase of a run that ends in a noun, up to five words, is recorded. Each is counted under a **key**:

- the last noun in its base form, so "loan periods" and "loan period" are one phrase;
- English modifiers as written;
- German modifiers in their base form, because their endings change with the case;
- German plurals the lemmatizer does not know are folded afterwards, by comparing forms without umlaut and ending
  ("Hörbuch", "Hörbücher").

For each key the scan keeps: the count, the count as a whole run, the written forms, where it stands (heading,
bold, table header, glossary section), sections and pages, up to 14 sentences, and the longer phrases it was
found inside.

**Names are left out.** A phrase that holds a proper noun inside an entity marked as organisation or place, where
that word is rare in ordinary language, is counted as a name. A phrase that is a name in half its uses or more is
dropped.

In English, three kinds of phrase are taken that the plain rule would miss: a noun with an -ing word that names an
activity together with it ("load balancing", "incident handling"); a describing word that says little by itself
("general", "main", "normal") where it comes back with the same noun at least twice ("general ledger"); and "term"
after a noun, where it is a span of time or a condition and not a word about the text ("renewal term").

## 5. Read what the document says about its terms

**Definitions**, strongest first:

| Kind | Pattern (English) | Pattern (German) |
|---|---|---|
| means | `X means / is defined as / refers to / denotes …` | `Unter X versteht man …`, `X bezeichnet / bedeutet / steht für …` |
| table | a table with a term column and a definition column, or short names beside sentences | the same |
| line | `X: …` or `X – …` in a glossary section, in bold, or naming a known phrase | the same |
| named | `… (the "Supplier")`, `(hereinafter "X")` | `(nachfolgend „X“)`, `(im Folgenden X genannt)` |
| is | `X is a/the … ` opening a sentence, at least five words after the verb | `X ist ein/eine/der … ` |

Further forms, as laws, standards and articles write them:

| Kind | Pattern (English) | Pattern (German) |
|---|---|---|
| means, with a qualifier | `X, for the purposes of this part, means …`, `X, as used in …, is …` | `X im Sinne dieses Gesetzes ist / sind …` |
| table: entry of a list of definitions | in a section headed Definitions: `“X” a card that …` | in a section headed Begriffsbestimmungen: `„X“ eine Stelle, die …` |
| line: run-in heading | a name in bold that opens a paragraph or sentence, then a full stop or colon, then what it is: `Private cloud. The infrastructure is …` | the same |
| is: by its kind | `Xs are Ys that / with / of …`: no article, but a kind of thing (a phrase of its own) that is narrowed down | `Xe sind Ye, die …` |
| is: named after its description | `… is called / known as / referred to as X` | `… heißt X`, `… wird als X bezeichnet`, `Als X wird … bezeichnet` |
| named: in brackets after a verb | `… set back on the shelf (reshelving)` | `… in ein Buch eingetragen (Bandkatalog)` |

The definition is the text after the pattern, with a capital first letter and a full stop. For "named", it is the
text before the brackets. An "is" definition is skipped when X is one everyday word ("the result is a …").

- The headword of a definition is taken whole, as it is written, also where the grammar sees only its nouns:
  "Einschränkung der Verarbeitung", "holder of a pass".
- For a run-in heading the definition is the sentence after the name and one more, and it ends where the next
  bold name begins. "Note.", "Example.", "Hinweis." and one everyday word are not names.
- For "is called", what is named is the grammatical subject of the verb with all that hangs on it. A sentence that
  opens with "this", "it", "dies", "das" names nothing. X must be a phrase the grammar saw.
- What counts a paragraph, a list entry or a footnote is set aside before any pattern is tried: "(a) ", "2. ",
  "b) ", or a bare number before a capital. "(a) Day pass means …" is read as "Day pass means …".
- "A room is any …", "Ein Raum ist jeder …": with "a/an" the sentence speaks of the kind of thing as such and
  defines it, also when the word is an everyday one. "The room is a …" does not.
- A short form set in bold together with the name ("Software as a Service (SaaS).") becomes another name of the term.
- A name in brackets counts only right after a verb, so that "Bücher (Bände)" stays another name and not a
  definition. An abbreviation in brackets is handled as another name.

**Other names:**

- An abbreviation in brackets after its long form, or the reverse. The letters of the short form must occur in
  order in the long form, starting with the same letter. German compounds may give several letters
  (Bestellanforderung, BANF).
- `X, also known as Z`; `X, auch Z genannt`.
- A phrase that turns out to be another term's other name is merged into that term.

**Kind-of hints:**

- From an "is" definition: the first phrase after the verb ("The lending branch is the branch that …" gives
  lending branch → branch). After "kind/type/form of", the next phrase is taken.
- `Ys such as A, B and C`; `Ys wie A, B und C`.
- From a sheet: each value of a column of kinds is a kind of what the column is called ("Fee waiver" → "Request kind").

A hint is kept only when both terms are in the result. It is shown in the review list. When the term is accepted,
the hint is kept with it as a note and shows up as a proposal on the Taxonomy page; nothing is placed by itself.

## 6. Score and rank

For a phrase *a* with *n* words:

```
own(a)   = count(a) − average count of the longer phrases a is part of      (C-value; only longer phrases seen twice or more)
spec(a)  = mean over its words of clamp((5.7 − zipf(word)) / 2.6, 0, 1.3)
base     = log2(n + 1) × own(a) × (0.12 + spec(a))
score    = base + boost × (0.45 + min(1, spec(a)))
```

`zipf` is the word's frequency in ordinary language from `wordfreq`: about 7 for "the", 5 for "week", 3 for
"waiver", 0 for an unknown word. Common words therefore need to occur often to count; rare ones do not.

| Boost | Value |
|---|---|
| the document defines it | 6.0 |
| has another name | 3.5 |
| stands in bold | 2.4 |
| heads a table column, or labels a field of a form | 2.4 |
| listed as a value of a column of kinds | 2.4 |
| in a heading and also in the text | 1.4 |
| in a glossary section | 1.0 |
| each further section it occurs in (up to 4) | 0.35 |

Penalties: a phrase whose noun points at the text itself ("section", "day", "Fall") is scaled by 0.4 unless it is
defined or frequent; so is a single word that stands only in a heading.

**Length and standing.** How much a phrase has to show for itself grows with its length. These apply to a phrase
that is neither defined nor has another name:

| Case | Scale | Why |
|---|---|---|
| never the end of its run of words, and never the whole run | × 0.3 | a piece that lacks the noun the run is about ("userspecific application" from "userspecific application settings") |
| three words or more as written, seen once, not set apart | × 0.35 | on real documents about one such phrase in fifty is a term |
| two words, seen once, never the whole run | × 0.35 | |
| German, two words of ordinary rarity, seen once | × 0.5 | German forms its terms as one word; a describing word and a noun need to come back |
| one rare word, seen once, standing by itself | × 1.25 | in German usually a compound, and those are the terms |

"As written" counts a hyphenated word as one: "multi-tenant model" is two words. "Set apart" means bold, in a
heading, heading a table column, a value of a column of kinds, or in a section of definitions, where every term
stands once by design.

**Sections that are not read for terms:** a section whose heading is References, Notes, Footnotes, Bibliography,
Sources, Further reading, External links, See also, or Literatur, Einzelnachweise, Quellen, Weblinks, Siehe auch,
Anmerkungen, Fußnoten. They hold authors, titles and publishers.

The score sorts the result into three bands:

| Band | Condition | In the review list |
|---|---|---|
| likely | score ≥ 2.6, or defined by the document | shown, ticked |
| possible | score ≥ 1.15 | shown, not ticked |
| weak | score ≥ 0.55 | not shown; passed to the model when an outside service is used |

Each term carries up to three evidence sentences: the defining sentence first, then sentences that open with the
term or have it as their subject, then by a middling length. Sentences from different places are preferred.

**What is no term.** Some things the grammar sees as a phrase are left out whatever their score:

- A web address, an e-mail address, a file name or path (`CHANGELOG.md`, `docs/rules.md`) and a name out of a
  program (`load_plan`): they are written for a machine.
- The name of a place or a person, and a date, a time or a count ("Vienna", "19th century", "March"), unless the
  document defines it.
- In English, a single word that the document uses almost only inside longer phrases which are terms themselves:
  "infrastructure" beside "cloud infrastructure" and "infrastructure as a service". At least half its uses must lie
  inside such terms and at most a fifth stand by themselves. German writes such terms as one word, so there the
  single word is the term and the rule does not apply.
- A label that does not read as a name: more than one sentence, a verb in a personal form, an opening "and", "it" or
  superlative, an ending such as "with the", or figures only. This catches a sentence set in bold, and running text
  in two columns that looks like a table of terms and meanings.
- In a section of definitions, the terms defined are listed once by design, so standing there once counts for them.
  It does not count for the other phrases of the definitions: German phrases of two words and more, English ones of
  three and more.

## 7. Ask the model (optional)

Only when **Read with the assistant** is used.

- Terms the document defines are **not sent**.
- The remaining phrases, at most 120 by score, go in groups of 10 (a model on this computer) or 20 (an outside
  service). A model on this computer is not given the weak band: small models are slow and keep too much of it. Each line is the phrase, its other names, and up to two evidence sentences of at most 220 characters.
- Read with an outside service, a document goes to the model as text, once: a short one (up to 3,000 words) whole,
  a longer one in parts of that size, cut between blocks and before a heading where a part is more than half full.
  At most 10 parts of one document (about 30,000 words), and 30 parts for a batch of files; what lies beyond goes
  the other way, each phrase with its sentences. A phrase is asked about once, with the first part it stands in.
- How many phrases are asked about grows with the text: about one for every ten words, and no more than 120 for
  every 3,000 words.
- A sheet's rows are never handed over as text, and a model on this computer never gets the text: for both, each
  phrase goes with its sentences.
- The model answers per number: `{"n": 3, "keep": true, "definition": "…", "quoted": true}`. It is told to drop
  everyday words, pieces of longer terms, names and reading slips, and to keep a phrase when in doubt.
- **Definitions.** The model is told to copy the document's words where the document says what a term is, and to
  write a sentence of its own only where it does not. The app does not take its word for which is which: a
  definition counts as the document's own ("from the document") when at least 60% of its runs of three words stand
  in the text as they are; otherwise it is marked "drafted".
- **Terms the list lacks.** With each part of the text, the model is asked once for up to 25 terms that stand in
  it and are not in the list. One is taken only if the document contains it as written; it is marked
  "named by the assistant" and is not ticked.
- **What the model leaves out** stays at the end of the review list, in a folded group, unticked. Ticking one
  brings it back.
- If the model fails part-way, everything found until then stays, and phrases it was not asked about are kept
  when they are at least "possible".

A sheet is put to the model as a document is: its phrases with the cells they stand in, never the sheet as a
whole and never the columns of people.

## 8. Compare with the vocabulary

Each term is matched against the terms already in `vocabulary.ttl`:

1. the same name (ignoring case and punctuation) → **already there**;
2. the name equals another name of an existing term, or differs by a letter or two → **same thing under another
   name**;
3. with the assistant: the closest existing terms by embedding are put to the model, and its "same" counts only
   when the two are close by themselves;
4. the same name with definitions that share no word → **same name, another meaning**;
5. otherwise → **new**.

## 9. Review and save

The review list shows for every term: name, definition, other names, whether the definition is **from the
document** or **drafted**, and the evidence with page and section. Likely terms are ticked.

Accepted terms are written to `vocabulary.ttl` as `skos:Concept`:

| Property | Content |
|---|---|
| `skos:prefLabel` | name |
| `skos:definition` | definition |
| `skos:altLabel` | other names |
| `dcterms:source` | file name and page |
| `vs:term_status` | `draft` |
| `skos:editorialNote` | "Suggested by the assistant", unless the definition is the document's own |

## Several files at once

`core/readings.py` reads a batch of documents in the background and gives one list to review.

1. **The queue.** Files are kept in the workspace (`.ontodesk/readings/in`) and read one after the other, steps 1
   to 6 above. What a file gives is kept by the checksum of its content (`.ontodesk/readings/cache`), so the same
   file is never read twice, in this batch or a later one.
2. **Pooling.** The phrases of all files become one list. The same phrase (same language, same key) in several
   files is one term with:
   - the name written most often;
   - other names from every file;
   - every definition the documents give it: the one most files agree on is taken, the others are shown beside it;
   - evidence sentences from different files first, each naming its file;
   - a score that is the best of its files plus 0.6 for every further file. A weak phrase listed by two files is no
     longer weak; one listed by three is ticked.
   - Each file also keeps, in short, the phrases too faint for its own list (a score from 0.2). Such a phrase is
     offered when at least two files have it and their scores together reach the bar of 1.15. It comes without a
     tick. A document read by itself is not affected.
3. **The model, once per term.** Terms no document defines are put to the model in groups, each with up to three
   sentences taken from different files. Four questions are under way together with an outside service, one with a
   model on this computer. "Too many requests" makes a question wait and try again; an answer that cannot be read
   is asked for once more, then that group goes without the model. A single short document is given whole, as in
   step 7.
4. **The list.** It is saved (`.ontodesk/readings/result.json`) and compared with the vocabulary each time it is
   opened. Accepted rows go into the vocabulary and leave the list; the rest wait, also after the app is closed.

Speed comes from four things, none of which changes the result: scanned pages are recognised several at once
(half the processor's cores, six at most), questions to the model run four at a time, a term is asked about once
for the whole batch, and nothing is read twice.

A reading stops when the app is closed. Files that were finished are kept; the others are read on **Read the rest**.

## Measuring quality

`tests/corpus` holds made-up documents in English and German, each written as a Word file and as a PDF, with the
list of terms a careful reader would name. Run:

```
uv run --extra test python -m tests.corpus.score
```

It prints, per document: the share of expected terms found (recall), the share of offered terms that are right
(precision), how many definitions and other names were read, and what was missed or wrong. The same figures are
compared with the earlier plain rules. `tests/test_termscan.py` fails when the figures fall below their floors.

Besides the two policy documents, the folder holds a presentation (`deck`), three sheets (`RECORDS`, `FORM`,
`GLOSS_SHEET`) and a glossary table (`GLOSSARY`), each built to have what real files have: boxes out of order, a
footer, notes, a diagram, a chart and a hidden slide; a title above the heading row, a column of people, a column
of kinds and a column of sentences. `tests/test_termscan.py` checks what is read from each.

Results on the two policy documents, without a model:

| Document | Recall, plain rules | Recall | Precision | Definitions read |
|---|---|---|---|---|
| English | 0.26 | 0.80 | 0.72 | 9 of 9 |
| German | 0.44 | 1.00 | 0.84 | 8 of 8 |

The same documents as scans (every page a picture, no text in the file) give the same recall and the same
definitions: English 0.80 with 9 of 9, German 1.00 with 8 of 8.

These documents are small and clean. Figures on real documents are lower; they are measured separately.

### On real documents

`tests/eval` measures on public documents: laws, standards, guides, manuals and articles, eleven in English and
eleven in German. `sources.json` names them with address and checksum; they are fetched into a folder Git ignores.
`gold/` holds one list of terms per document, drawn up by reading it (`gold/GUIDE.md` says how).

```
uv run --extra data python -m tests.eval.run            # the working set
uv run --extra data python -m tests.eval.run --lists    # with what was missed and wrongly offered, by kind
uv run --extra data python -m tests.eval.run --check    # against the baseline
```

- **Two sets.** Twelve documents may be looked at while the term finding is improved. Ten are locked: they are run
  with `--locked` at milestones and show numbers only. A change that helps the first set and not the second was
  fitted to the test.
- **Stage by stage.** For every expected term: does it stand in the text the app read, did the app see it as a
  phrase, is it among the terms offered, and was its definition taken over.
- **Errors by kind.** A missed term is not read, not seen as a phrase, or ranked out. A wrong proposal is a
  reference or number, a term with extra words, a piece of a term, an everyday word, or other.
- **The gate.** `baseline.json` holds the last accepted numbers. A change is kept when the total rises and no
  document loses more than two points on terms found, right proposals or definitions (or more than one term, where
  its list is so short that one term is more than two points). `LOG.md` lists what each
  change did.

Rules alone, no model (working set / locked set):

| | Terms found | Proposals that are right | Definitions taken over |
|---|---|---|---|
| Before the definition forms above | 67% / 73% | 59% / 57% | 21% / 8% |
| With them | 67% / 74% | 59% / 57% | 49% / 24% |
| With the rules on length and the lists of sources left out | 69% / 74% | 67% / 71% | 50% / 24% |
| With counters set aside and the two further forms | 70% / 75% | 67% / 72% | 56% / 32% |

The lists were drawn up by one reader each and not yet checked by a second person.

With the assistant (`--model`; a small hosted model; not part of the gate, since it depends on the model and sends
the documents out), working set / locked set:

| | Terms found | Proposals that are right | Defined terms with a meaning | of these in the document's own words |
|---|---|---|---|---|
| Rules alone | 70% / 75% | 67% / 72% | 56% / 32% | all |
| With the assistant | 82% / 79% | 75% / 73% | 94% / 94% | 103 of 180 / 119 of 159 |

Two to five questions and 15 to 45 seconds per document. Whether a meaning the model wrote itself is right was not
checked. Two runs of the same model differ by a few points.

## Limits

- **Languages:** English and German only.
- **Text recognition** was measured on clean pictures made from the test documents, where it found the same terms
  as in the text. Real scans (skewed, stained, low resolution, stamps, handwriting) will do worse; handwriting is
  not read at all. Diagrams give their words, not their meaning.
- **Speed:** a scanned page takes about two to four seconds on a processor without a graphics card.
- **PDF layout:** the rules for columns and for tables without lines are rules of thumb. A list set in two short
  columns can be taken for a table; a table with very long cells for columns of text.
- **Sheets:** a sheet of 150,000 rows takes about ten seconds. What a sheet is (glossary, form, records) and what a column holds are told by rules of thumb. A
  heading row spread over two rows, merged cells, or several tables on one sheet are not handled. A label or
  heading that the grammar does not see as a noun phrase ("Hold period", read as a verb and a noun) is offered only
  in part. Formulas are read by their last saved value.
- **Presentations:** the order within a slide is by the top-left corner of each box, which is right for most
  slides and wrong for free layouts. Text inside embedded objects (an Excel table pasted as an object) is not read.
- **One-off terms:** a term that occurs once, in ordinary words, scores low and reaches the list only through the
  model.
- **Grammar errors:** the parser sometimes takes a verb for a noun, which gives a wrong phrase. These score low
  and the model is asked to drop them.
- **Definitions by "is":** "X is a …" is taken as a definition whenever X opens the sentence, which can be wrong
  for a sentence that only describes X.
