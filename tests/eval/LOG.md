# What each change did

One line per change to the term finding that went through the gate (`python -m tests.eval.run --check`).
Figures are for the working set unless a line says "locked". A change that is turned down is noted too, with the reason.

| Date | Change | Found | Right | Meaning | Total | Kept |
|---|---|---|---|---|---|---|
| 2026-12-08 | Baseline before any change | 67% | 59% | 21% | 41.3 | – |
| 2026-12-08 | A numbered list read as a table becomes a list again (reader) | 66% | 59% | 21% | 41.3 | with the next line: it changes nothing by itself |
| 2026-12-08 | Entries of a list of definitions: headword in quotes, "X im Sinne … ist", "X, for the purposes of …, means"; the whole headword is taken, also with "of" or a genitive inside | 67% | 59% | 36% | 48.7 | yes |
| 2026-12-08 | A name in bold that opens a sentence, closed by a full stop or colon, is defined by what follows | 67% | 59% | 42% | 51.6 | yes |
| 2026-12-08 | Defined by its kind without an article ("Xs are Ys that …"); named after its description ("… is called X", "… heißt X", "Als X wird … bezeichnet"); a name in brackets after a verb | 67% | 59% | 49% | 55.5 | yes |
| 2026-12-08 | Milestone, locked set: total 35.7 → 44.0, definitions 8% → 24%, no document dropped | | | | | – |
| 2026-12-08 | "See also" terms of one list made optional, as the guide says (list correction, not a change to the app) | | | | | – |
| 2026-12-08 | The gate now allows a document to lose one term where its list is so short that one term is more than two points (agreed with the owner) | | | | | – |
| 2026-12-08 | Length rules (a phrase of three words or more seen once, a German two-word phrase of common words seen once, a piece that never ends its run; a hyphenated word counts as one; sections of definitions exempt) together with: lists of sources not read, web-page furniture and citation marks left out, italics count as bold only where they open a paragraph or entry | 69% | 67% | 50% | 58.6 | yes. Right proposals 59% → 67%; locked: 57% → 71%, total 44.0 → 48.1. One working document shows a drop that is the list correction above, not a loss |
| 2026-12-08 | English definitions: a counter before a definition is set aside ("(a) Day pass means …", a footnote number); "A/An X is any …" defines also an everyday word; the short form set in bold with the name ("Software as a Service (SaaS).") | 70% | 67% | 56% | 61.6 | yes. Locked: definitions 24% → 32%, total 48.1 → 52.2; one locked English law 1 → 31 of 38 |

## With the assistant

Measured with `--model` (the service and model set up in the app's state folder). Not part of the gate: it depends on the model, costs money and sends the documents out.

| Date | Model | Set | Found | Right | F1 | Has a meaning | Notes |
|---|---|---|---|---|---|---|---|
| 2026-12-08 | a small hosted model, through a gateway | working, rules alone | 70% | 67% | 0.68 | 56% | |
| 2026-12-08 | the same | working, with the assistant | 71% | 76% | 0.72 | 84% | 28 questions, about 3 minutes for 12 documents |
| 2026-12-08 | the same | locked, rules alone | 75% | 72% | 0.73 | 32% | |
| 2026-12-08 | the same | locked, with the assistant | 72% | 77% | 0.74 | 87% | 20 questions, about 2 minutes for 10 documents |

"Has a meaning" counts a meaning written by the model like one taken from the document; whether it is right was not checked.
| 2026-12-08 | the same | working, assistant names missing terms, quotes the document, keeps when in doubt | 80% | 74% | 0.76 | 93% | 99 of 180 defined terms carry the document's own words; it named 130 terms the list lacked, 73 of them expected |
| 2026-12-08 | the same | locked, the same | 82% | 75% | 0.78 | 93% | 121 of 159 in the document's own words; named 115, 46 expected |
| 2026-12-08 | the same | working, long documents sent in parts | 82% | 75% | 0.78 | 94% | the long German article 47% → 71% found; 30 questions for 12 documents |
| 2026-12-08 | the same | locked, the same (no long documents there) | 79% | 73% | 0.76 | 94% | within the run-to-run spread of the model |
| 2026-12-10 | none | working, rules alone, after rules against what is no term | 70% | 71% | 0.70 | 56% | names of places and people, dates, addresses, file names; a word that only lives inside longer terms (English); names that do not read as names; ordinary phrases of a definitions section |
| 2026-12-10 | none | locked, the same | 75% | 77% | 0.76 | 32% | found unchanged; right 72% → 77% |
| 2026-12-10 | a small hosted model, through a gateway | working, with the assistant, after the rules against what is no term | 82% | 76% | 0.78 | 92% | 30 questions, about 4 minutes; 101 of 180 defined terms in the document's own words; the model named 225, 98 expected |
| 2026-12-10 | the same | locked, the same | 83% | 78% | 0.80 | 94% | 20 questions, about 3 minutes; 109 of 159 in the document's own words; named 111, 52 expected |
| 2026-12-10 | none | working, rules alone, after three more kinds of English phrases | 71% | 71% | 0.70 | 56% | a noun with an -ing word ("load balancing"), a describing word that keeps coming back with its noun ("general ledger"), "term" after a noun ("renewal term"). Tried and not kept: terms with "of" (more wrong than right), "definition", "word" and the like after a noun |
| 2026-12-10 | none | locked, the same | 75% | 77% | 0.76 | 32% | unchanged |
| 2026-12-10 | none | each document cut into four parts and read as a batch, rules alone | – | – | – | – | faint phrases are kept per file and offered when the files together carry them over the bar. Batch list against the one before: working en 68.0 → 69.2% found, de 77.8 → 78.5%; locked en 66.7 → 67.6%, de 79.7 → 80.0%; right unchanged in all four. Tried and not kept: offering every phrase over the bar instead of the first 200 of a document (more found in one long document, right fell by up to ten points in three) |
