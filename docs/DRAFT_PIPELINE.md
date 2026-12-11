# How a draft is made

The **Draft** page turns documents into a first ontology. This page says who does what: the rules of the app, and
the model.

In short: rules decide **which** phrases and sentences are looked at. The model decides **what they mean and how
they hang together**. Rules then check what the model said. The model never gets the whole documents.

```mermaid
flowchart TD
    A[Documents] --> B[1 Read the files]
    B --> C[2 Find candidate phrases and definitions]
    C --> D[3 Pool and rank, keep the best 500]
    D --> E[4 Model: parts of the questions, field, kinds]
    E --> F[5 Model: which phrases are concepts, and what they mean]
    F --> G[6 Rules: check, sift, merge]
    G --> H[7 Model: tree, relations, coverage]
    H --> I[8 Rules: check relations and tree]
    I --> J[Draft for the person to correct]
```

## 1. Before the model: rules only

| Step | What happens |
|---|---|
| Read the files | PDF, Word, PowerPoint, Excel, web pages, text, or a zip of them. Headings, pages and tables are kept. Scanned pages go through text recognition |
| Find candidate phrases | A language-processing step picks out the phrases that could be terms, each with the sentences it stands in |
| Find definitions | Sentences in which the document itself says what a phrase means ("X is …", "X means …") are recognised |
| Pool across files | The same phrase from several documents becomes one candidate, with a count and the files it came from |
| Rank and cut | Phrases the documents define come first, then by how much speaks for a phrase. At most 500 go on |
| Pick sentences for relations | Sentences that name concepts of two kinds are selected, at most 40 |

[TERM_EXTRACTION.md](TERM_EXTRACTION.md) describes the first three steps in detail.

## 2. What the model is asked

Each line is one kind of request. The model sees phrases and sentences, not the documents.

| Request | What the model gets | What it answers |
|---|---|---|
| Parts of the questions | Your competency questions | Each question split into simple parts (at most 6 per question) |
| The field | Phrase names and file names. Only when you gave no description | What the documents are about |
| The kinds | The field, the top phrases, the questions | The kinds of thing the field is about (at most 10, and up to 8 more that only the questions call for) |
| The concepts | Batches of 25 phrases with their sentences | For each phrase: a real concept or mere wording, its kind, its meaning, and whether it is one particular thing |
| The tree | The concepts of one kind | Which concept is a sort of which |
| The relations | The selected sentences | How the kinds are connected (at most 12) |
| What the questions need | The draft so far and the parts of the questions | Relations and attributes the questions call for (at most 24 each) |
| Coverage | The draft and the parts of the questions | Which parts the draft can answer, and what is missing for the others |

Up to four requests run at the same time; with a model on your own computer, one at a time.

## 3. After the model: rules again

| Check | What it does |
|---|---|
| The document's definition wins | Where the document defines a phrase, that definition stands, not the model's wording |
| Quoted meanings are verified | A meaning the model says it took from the text is looked up there. If it is not there, it is marked **drafted**, not **from the document** |
| Sifting | Rules take out what is no concept: mere wording, slide words and the like |
| Merging | Duplicates and singular and plural forms become one concept |
| Individuals | A case or report number, or a code, is marked as an individual, not a class |
| Relations | A relation is dropped when one of its ends is not a kind, or its sentence does not exist |
| The tree | Nothing may end up under itself |

## 4. When the model is slow or weak

| Case | What the app does |
|---|---|
| A request is not answered within 10 minutes | It is asked again in two halves, and those once more in halves. What is too slow even then is left out and named. The draft is made from the rest |
| The request for the kinds is too slow | It is asked a second time. If that fails too, the draft stops: nothing can go on without the kinds |
| The service says it is busy | The app waits and asks again, up to five times |
| An answer is not in the form asked for | It is asked once more, then counted as no answer |
| The draft is poorer than it should be because of the model | A red line above the draft says so and names what the model left unanswered |

The red line appears only for what the model demonstrably did not do: no usable answer for at least 15% of the
phrases, no tree, no relations, nothing on what the questions need, or nothing on coverage. A model that answers
everything in the right form but judges badly is not caught: the app cannot measure that.

## 5. What this means in practice

- A weak model still gets good input, but judges it badly. The result depends on the model more than on anything
  else. The Draft page says so in a red line before you start.
- A slow model does not lose the draft, but it takes long.
- A draft runs on the side of the app, not in the browser page. Moving to another page or tab does not stop it.
  Closing the app does.
- Nothing is written before you press **Write**.
