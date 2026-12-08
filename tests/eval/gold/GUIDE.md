# How a term list is drawn up

One file per document, named after the document's id, tab-separated:

```
term<TAB>kind<TAB>other accepted forms, separated by |
```

Lines that start with `#` are notes.

## What goes in

Only what stands in the document's text, in some form. Read the whole text; do not add terms from your own knowledge of the field.

| kind | what it is |
|---|---|
| `defined` | A term whose meaning the document states: a definition sentence ("X is a …", "X means …", „X“ ist …), a glossary or legal definition, a name given in brackets after its description, a heading followed by what it is. |
| `term` | A term of the document's field that a glossary of that field would list, and that the document uses without defining it. Be strict: when in doubt, it is `optional`. |
| `optional` | Accepted when offered, never counted as missed. Everyday nouns that are not really terms of the field, borderline phrases, named systems, standards, organisations and laws. List these generously: every noun or noun phrase of the text that a careful reader could reasonably offer belongs here if it is not `defined` or `term`. |

Never listed: persons, places, dates, numbers, authors and titles from reference lists, page furniture (headers, footers, navigation).

## How a term is written

- Base form, as a glossary would print it: singular, without article. English in lower case unless it is a proper name. German with its noun capitals, adjective in the form used without article ("personenbezogene Daten", "öffentliche Stelle").
- The longest form that is the term, not a piece of it: "library classification system", not "classification system" alone, unless the text also uses the shorter one by itself.
- Other accepted forms in the third column: abbreviations ("Software as a Service" with `SaaS`), spelling variants, a shorter or longer form the text uses for the same thing. Plural and case endings need no entry; they are matched anyway.

## Check before saving

- Every `defined` and `term` entry occurs in the text (search for it).
- No entry appears twice, also not once as a term and once as another form.
- The first lines say who drew the list up and that no second person has checked it.
