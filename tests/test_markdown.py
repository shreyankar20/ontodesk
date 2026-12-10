"""A Markdown file is read as what a reader sees: a link is its text, pictures and notes are no text, tables are tables."""

from ontodesk.core import docs, termscan

EN = """---
title: Lending desk handbook
tags: [desk, lending]
---

# Lending desk handbook

![The desk at the north entrance](img/desk.png "the desk")

A **renewal** is an extension of a loan before its due date.[^1] See the [fee schedule](https://example.org/fees "all fees")
and the [house rules][rules] for what a late return costs.[[4]](#cite_note-4)

Hold shelf
----------

*Hold shelf* means the shelf where reserved volumes wait for their reader. A *nice* day does not matter here.

- [x] A [courier run](https://example.org/courier) is a delivery between branches.
- A stack request is a request for a volume from the closed stacks,
  placed at the desk or online.
1. Readers show their pass.

| Term | Meaning |
|------|---------|
| Day locker | A locker that is emptied every evening. |
| Carrel \\| booth | A desk with walls for one reader. |

```python
overdue_fee = days * rate   # a comment about a fee engine
```

> A reading slip is a note that says which volume a reader asked for.

Recall notice: a letter asking for a volume back before its due date.

[rules]: https://example.org/rules
[^1]: Renewals were introduced with the new desk.
"""

DE = """Leihstelle
==========

Eine **Vormerkung** ist die Bestellung eines entliehenen Bandes.
Die [Mahngebühr](https://example.org/gebuehren) ist eine Gebühr für die verspätete Rückgabe.

*Magazinbestellung* ist die Bestellung eines Bandes aus dem geschlossenen Magazin.
"""


def blocks(text):
    return docs.blocks_of("handbook.md", text.encode())


def test_what_a_reader_sees():
    got = blocks(EN)
    text = "\n".join(b["text"] for b in got)
    assert "example.org" not in text and "img/desk" not in text and "](" not in text and "[^1]" not in text and "[4]" not in text      # no addresses, pictures or pointers to notes
    assert "title:" not in text and "overdue_fee" not in text and "Renewals were introduced" not in text      # no settings, no code, no note text
    assert "See the fee schedule and the house rules for what a late return costs." in text                   # a link is its text
    heads = [(b["text"], b["level"]) for b in got if b["kind"] == "heading"]
    assert heads == [("Lending desk handbook", 1), ("Hold shelf", 2)]                                          # with # and underlined
    items = [b["text"] for b in got if b["kind"] == "item"]
    assert items == ["A courier run is a delivery between branches.", "A stack request is a request for a volume from the closed stacks, placed at the desk or online.", "Readers show their pass."]
    table = next(b for b in got if b["kind"] == "table")
    assert table["rows"] == [["Term", "Meaning"], ["Day locker", "A locker that is emptied every evening."], ["Carrel | booth", "A desk with walls for one reader."]]
    assert any(b["text"].startswith("A reading slip is a note") for b in got)                                  # a quotation is read as what it says
    assert any(b["text"] == "Recall notice: a letter asking for a volume back before its due date." for b in got)


def test_names_set_apart():
    got = blocks(EN)
    strong = [s for b in got for s in b["strong"]]
    assert "renewal" in strong and "Hold shelf" in strong      # bold anywhere; italics where they open the paragraph
    assert "nice" not in strong                                # italics inside a sentence are stress, not a name


def test_terms_and_definitions_come_out_in_both_languages():
    found = {t["name"].lower(): t for t in termscan.scan(blocks(EN))["terms"]}
    assert "renewal" in found and "extension of a loan" in (found["renewal"].get("definition") or "").lower()
    assert "hold shelf" in found and "courier run" in found and "recall notice" in found
    assert not any("example" in name or "http" in name or "img" in name for name in found)
    de = {t["name"].lower(): t for t in termscan.scan(blocks(DE))["terms"]}
    assert "vormerkung" in de and "mahngebühr" in de and "magazinbestellung" in de
    assert [b["text"] for b in blocks(DE) if b["kind"] == "heading"] == ["Leihstelle"]


def test_plain_text_files_are_read_as_before():
    plain = docs.blocks_of("notes.txt", b"A [bracketed] note with a_b_c and 2 * 3 * 4 stays as it is.\n")
    assert plain[0]["text"] == "A [bracketed] note with a_b_c and 2 * 3 * 4 stays as it is."
    md = docs.blocks_of("notes.md", b"Shelf marks such as a_b_c and sums like 2 * 3 * 4 keep their signs.\n")
    assert md[0]["text"] == "Shelf marks such as a_b_c and sums like 2 * 3 * 4 keep their signs."
