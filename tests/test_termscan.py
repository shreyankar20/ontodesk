"""Reading documents for terms: the blocks of a Word file and a PDF, and how well terms are found in made-up documents."""
import pytest

from ontodesk.core import docs, termscan

from . import corpus
from .corpus import score


def test_a_word_file_and_a_pdf_are_read_with_their_headings_bold_tables_and_pages():
    word = docs.blocks_of("policy.docx", corpus.docx(corpus.EN))
    assert [b["text"] for b in word if b["kind"] == "heading"][:3] == ["Lending Policy of the Riverbend Library Network", "1 Definitions", "2 Borrowing"]
    member = next(b for b in word if b["text"].startswith("Member means"))
    assert member["strong"] == ["Member"] and member["section"].endswith("› 1 Definitions")
    assert next(b for b in word if b["kind"] == "table")["rows"][0] == ["Item type", "Loan period", "Renewals"]
    assert sum(b["kind"] == "item" for b in word) == 3

    long = corpus.EN + corpus.EN[1:]
    pdf = docs.blocks_of("policy.pdf", corpus.pdf(long, running="Riverbend circular"))
    assert max(b["page"] for b in pdf) >= 3 and [b["text"] for b in pdf if b["kind"] == "heading"][:2] == ["Lending Policy of the Riverbend Library Network", "1 Definitions"]
    assert not any("Riverbend circular" in b["text"] or b["text"].startswith("Page ") for b in pdf)         # the running title and page numbers are left out
    assert next(b for b in pdf if b["text"].startswith("Member means"))["strong"] == ["Member"]
    assert next(b for b in pdf if b["kind"] == "table")["rows"][1] == ["Book", "28 days", "2"]
    assert next(b for b in pdf if b["text"].startswith("An interlibrary loan is requested"))["text"].endswith("requesting branch.")      # lines joined into their paragraph
    # set in two columns, the text still reads column by column
    two = docs.blocks_of("policy.pdf", corpus.pdf(long, columns=2))
    assert [b["text"] for b in two if b["kind"] == "heading"][:4] == [b["text"] for b in pdf if b["kind"] == "heading"][:4]
    assert next(b for b in two if b["text"].startswith("Loan period means"))["text"] == "Loan period means the number of days for which an item may be kept before it has to be returned."
    with pytest.raises(Exception, match="could not be read|no text"):
        docs.blocks_of("x.pdf", b"%PDF-1.4 nothing here")


def test_terms_are_found_in_english_and_german_much_better_than_by_plain_rules():
    got = score.run(show=False)
    for name, least_recall, least_precision in (("en.docx", 0.75, 0.65), ("en.pdf", 0.75, 0.65), ("de.docx", 0.9, 0.75), ("de.pdf", 0.9, 0.75)):
        r = got[name]
        assert r["new"]["recall"] >= least_recall and r["new"]["precision"] >= least_precision, (name, r["new"])
        assert r["new"]["recall"] >= r["old"]["recall"] + 0.3 and r["new"]["precision"] >= r["old"]["precision"], (name, r["old"])
        assert r["sure"]["precision"] >= 0.75 and not r["new"]["bad"], (name, r["sure"], r["new"]["bad"])
        assert r["definitions"] in ("9/9", "8/8") and r["also"] in ("3/3", "2/2"), (name, r["definitions"], r["also"])


def test_a_definition_another_name_and_a_kind_of_are_read_from_the_sentences():
    by = {t["name"]: t for t in termscan.scan(docs.blocks_of("policy.docx", corpus.docx(corpus.EN)))["terms"]}
    assert by["Loan period"]["definition"] == "The number of days for which an item may be kept before it has to be returned."
    assert by["Overdue fee"]["also"] == ["late fee"] and by["Overdue fee"]["definition"].startswith("A charge raised for each day")
    assert by["Interlibrary loan"]["also"] == ["ILL"] and "ILL" not in by and "Late fee" not in by           # another name is not a term of its own
    assert by["Lending branch"]["broader"] == "Branch" and "Lending branch" in by["Branch"]["narrower"]
    assert by["Hold request"]["evidence"][0]["text"].startswith("A hold request is a request by a member")
    assert not any("Riverbend" in name for name in by)                                                       # the name of the organisation is not a term
    de = {t["name"]: t for t in termscan.scan(docs.blocks_of("r.docx", corpus.docx(corpus.DE)))["terms"]}
    assert de["Fernleihe"]["definition"].startswith("Die Ausleihe eines Mediums aus einem anderen Bibliotheksverbund") and de["Fernleihe"]["lang"] == "de"
    assert de["Mahngebühr"]["also"] == ["Säumnisgebühr"] and de["Bibliotheksverwaltungssystem"]["also"] == ["BVS"]
    assert de["Leihfrist"]["count"] >= 5 and "Leihfristen" not in de                                         # singular and plural are one term
    assert de["Gebende Zweigstelle"]["broader"] == "Zweigstelle"


def test_a_table_without_lines_and_three_columns_are_read_as_what_they_are():
    plain = docs.blocks_of("g.pdf", corpus.pdf(corpus.GLOSSARY, ruled=False))
    table = next(b for b in plain if b["kind"] == "table")
    assert table["rows"][0] == ["Term", "Meaning"] and [r[0] for r in table["rows"][1:]] == ["Reading slip", "Carrel", "Stack request", "Issue desk"]
    assert table["rows"][3][1].endswith("brought to the issue desk of the reading room.")                   # a cell over several lines is one cell
    assert [b["kind"] for b in plain] == ["text", "heading", "text", "table", "text"] or [b["kind"] for b in plain][-3:] == ["text", "table", "text"]
    by = {t["name"]: t for t in termscan.scan(plain)["terms"]}
    assert by["Reading slip"]["definition"] == "A paper form on which a member asks for a reference work." and by["Stack request"]["definition"].startswith("An order for an item kept")
    # running text in three columns reads column by column, as in one column
    long = corpus.EN + corpus.EN[1:]
    one = [b["text"] for b in docs.blocks_of("p.pdf", corpus.pdf(long)) if b["kind"] in ("text", "item")]
    three = [b["text"] for b in docs.blocks_of("p.pdf", corpus.pdf(long, columns=3)) if b["kind"] in ("text", "item")]
    assert three[:12] == one[:12] and " ".join(three) == " ".join(one)                # the same words in the same order; only a paragraph cut by a column break comes in two pieces
    # two columns of running text are not taken for a table
    assert not any(b["kind"] == "table" and b["rows"][0][0].startswith("This policy") for b in docs.blocks_of("p.pdf", corpus.pdf(long, columns=2)))


needs_ocr = pytest.mark.skipif(not (docs.ocr.available() and docs.ocr.latin()), reason="the text recognition model is not here: python packaging/fetch_ocr.py")


@needs_ocr
def test_a_scanned_page_is_read_like_a_page_of_text():
    for name, content, defined in (("en", corpus.EN, 9), ("de", corpus.DE, 8)):
        text = docs.blocks_of(name + ".pdf", corpus.pdf(content))
        scan = docs.blocks_of(name + ".pdf", corpus.scanned(corpus.pdf(content)))
        assert [b["text"] for b in scan if b["kind"] == "heading"][-2:] == [b["text"] for b in text if b["kind"] == "heading"][-2:]
        assert all(b["section"].endswith("read from a scan") for b in scan if b["kind"] == "text")
        a, b = termscan.scan(text)["terms"], termscan.scan(scan)["terms"]
        names = lambda ts: {t["name"].lower() for t in ts if not t["weak"]}      # noqa: E731
        assert len(names(a) & names(b)) >= 0.85 * len(names(a)), (name, sorted(names(a) - names(b)))
        assert sum(1 for t in b if t["definition"]) >= defined - 1, name
    de = {t["name"]: t for t in termscan.scan(docs.blocks_of("de.pdf", corpus.scanned(corpus.pdf(corpus.DE))))["terms"]}
    assert de["Mahngebühr"]["also"] == ["Säumnisgebühr"] and "Wiederbeschaffungskosten" in de               # umlauts and long compounds survive the scan
    # a table without lines, scanned
    scan = docs.blocks_of("g.pdf", corpus.scanned(corpus.pdf(corpus.GLOSSARY, ruled=False)))
    assert [r[0] for r in next(b for b in scan if b["kind"] == "table")["rows"]] == ["Term", "Reading slip", "Carrel", "Stack request", "Issue desk"]


@needs_ocr
def test_pictures_inside_word_and_powerpoint_files_are_read_where_they_stand():
    png = corpus.picture(corpus.GLOSSARY)
    word = docs.blocks_of("n.docx", corpus.docx_with_picture(["Notes on the reading room.", "End of the notes."], png))
    assert word[0]["text"] == "Notes on the reading room." and word[-1]["text"] == "End of the notes." and word[-1]["section"] == ""      # the picture's heading is not the document's
    inside = [b for b in word if b.get("picture")]
    assert inside and all(b["section"].endswith("read from a picture") for b in inside) and any(b["kind"] == "table" for b in inside)
    slides = docs.blocks_of("s.pptx", corpus.pptx_with_picture("Reading room", png))
    assert slides[0] == {**slides[0], "kind": "heading", "page": 1} and all(b["page"] == 2 for b in slides[1:])
    by = {t["name"]: t for t in termscan.scan(slides)["terms"]}
    assert by["Carrel"]["definition"].startswith("A small desk in the reading room") and "read from a picture" in by["Carrel"]["evidence"][0]["section"]
    # the same picture twice is read once; a small one (a logo) not at all
    from PIL import Image
    import io
    tiny = io.BytesIO()
    Image.new("RGB", (40, 40), "white").save(tiny, format="PNG")
    assert docs.blocks_of("t.docx", corpus.docx_with_picture(["Only text."], tiny.getvalue())) == docs.blocks_of("t.docx", corpus.docx_with_picture(["Only text."], tiny.getvalue()))
    assert [b["text"] for b in docs.blocks_of("t.docx", corpus.docx_with_picture(["Only text."], tiny.getvalue()))] == ["Only text."]


def test_the_fields_of_a_form_are_not_taken_for_definitions():
    sheet = "\n".join(["# Test sheet", "", "Threshold: No threshold – the check is applied to every loan.", "Testing: The following samples have been selected:",
                       "When: Monthly", "Type: Manual, Detective", "Reservation: asking for an item that is out on loan.", "Overdue fee: A charge for returning an item late."])
    by = {t["name"]: t["definition"] for t in termscan.scan(docs.blocks_of("sheet.md", sheet.encode()))["terms"] if t["definition"]}
    assert by == {"Reservation": "Asking for an item that is out on loan.", "Overdue fee": "A charge for returning an item late."}
    # under a heading that says these are definitions, a line counts as it stands
    listed = "\n".join(["# Definitions", "", "Threshold: No lower limit applies to loans."])
    assert {t["name"]: t["definition"] for t in termscan.scan(docs.blocks_of("d.md", listed.encode()))["terms"] if t["definition"]} == {"Threshold": "No lower limit applies to loans."}


def test_a_presentation_is_read_in_the_order_of_the_slide_with_its_notes_diagrams_and_charts():
    deck = docs.blocks_of("deck.pptx", corpus.deck())
    one = [b for b in deck if b["page"] == 1]
    # the title first, then top to bottom whatever the order in the file; the footer and the slide number are not there
    assert [b["text"] for b in one][:5] == ["Holds at the branch desk", "The pickup notice tells a member that an item is ready.", "Courier run", "Branch desk", "A hold request is kept on the hold shelf for seven days."]
    assert not any("Riverbend Library Network" in b["text"] or b["text"] == "7" for b in deck)
    notes = [b for b in one if b.get("notes")]
    assert [b["text"][:14] for b in notes] == ["A hold request", "Say that the c"] and notes[0]["section"].endswith("speaker's notes") and notes[0]["kind"] == "text"
    two = [b for b in deck if b["page"] == 2]
    assert [b["text"] for b in two if b.get("diagram")] == ["Hold request", "Shelf check", "Pickup notice", "Holds per branch", "Open holds", "Mill Lane branch", "Harbour branch"]      # no "12", "30"
    assert two[-1]["kind"] == "table" and two[-1]["rows"] == [["Step", "Done by"], ["Shelf check", "Branch desk"]]
    assert all(b["section"].endswith("hidden slide") for b in deck if b["page"] == 3) and len([b for b in deck if b["page"] == 3]) == 2
    by = {t["name"]: t for t in termscan.scan(deck)["terms"]}
    assert by["Hold request"]["definition"].startswith("A request by a member to reserve an item")        # the definition stands in the notes only
    assert "speaker's notes" in by["Hold request"]["evidence"][0]["section"] and {"Pickup notice", "Courier run", "Branch desk"} <= set(by)


def test_a_sheet_is_read_for_what_it_is_made_of():
    # records: headings, a column of kinds, a column of sentences; the column of people is left out
    blocks = docs.blocks_of("requests.csv", corpus.csv_of(corpus.RECORDS))
    assert blocks[0] == {**blocks[0], "kind": "heading", "text": "requests"} and blocks[1]["text"] == "Requests at the branch desk, spring"      # the title above the heading row
    heads = next(b for b in blocks if b.get("at") == "column headings")["rows"][0]
    assert heads == ["Request no", "Member", "Request kind", "What happened", "Days open"]                  # "Handled by" holds people
    kinds = next(b for b in blocks if b.get("category"))
    assert kinds["rows"] == [["Request kind"], ["Hold request"], ["Fee waiver"], ["Interlibrary loan"], ["Lost item report"]]
    cells = [b for b in blocks if b["kind"] == "text" and "What happened" in b["section"]]
    assert len(cells) == 8 and cells[0]["section"] == "requests · What happened · row 1" and not any("example.org" in b["text"] for b in blocks)
    by = {t["name"]: t for t in termscan.scan(blocks)["terms"] if not t["weak"]}
    assert {"Hold request", "Fee waiver", "Interlibrary loan", "Lost item report", "Pickup notice", "Courier run", "Overdue fee", "Branch desk"} <= set(by)
    assert by["Fee waiver"]["broader"] == "Request kind" and "listed as a value of a column" in by["Fee waiver"]["why"]
    assert any("row" in e["section"] for e in by["Pickup notice"]["evidence"]) and not any(n.startswith(("R-0", "M-")) for n in by)

    # a form: labels beside what was filled in. The values are no definitions; a value that is a sentence is read
    form = docs.blocks_of("check.csv", corpus.csv_of(corpus.FORM))
    assert next(b for b in form if b["kind"] == "table")["rows"][0][:3] == ["Branch", "Checked by", "Check date"]
    assert [b["section"] for b in form if b["kind"] == "text"] == ["check · Finding · row 6", "check · Follow-up · row 7"]
    got = termscan.scan(form)["terms"]
    assert not any(t["definition"] for t in got) and {"Hold shelf", "Pickup notice"} <= {t["name"] for t in got} and not any("Lopez" in t["name"] for t in got)

    # a glossary under two title rows: the heading row is found, each row is a term with its meaning
    words = {t["name"]: t["definition"] for t in termscan.scan(docs.blocks_of("words.csv", corpus.csv_of(corpus.GLOSS_SHEET)))["terms"] if t["definition"]}
    assert words == {"Hold shelf": "The place in each branch where reserved items wait for their member.", "Courier run": "The van round that carries items between branches twice a week.",
                     "Stack request": "An order for an item kept in the closed stacks."}


def test_every_visible_sheet_of_a_workbook_is_read():
    pytest.importorskip("openpyxl")
    book = corpus.xlsx_of({"Requests": corpus.RECORDS, "Words": corpus.GLOSS_SHEET, "Scratch": [["Secret term", "x"], ["do not read", "y"]]}, hidden=("Scratch",))
    blocks = docs.blocks_of("book.xlsx", book)
    assert [b["text"] for b in blocks if b["kind"] == "heading"] == ["Requests", "Words"] and not any("Secret" in str(b) for b in blocks)
    by = {t["name"]: t for t in termscan.scan(blocks)["terms"]}
    assert by["Courier run"]["definition"].startswith("The van round") and by["Fee waiver"]["broader"] == "Request kind"
    assert by["Courier run"]["count"] >= 3 and any(e["section"].startswith("Requests") for e in by["Courier run"]["evidence"])      # defined on one sheet, used on the other


def test_every_row_of_a_long_sheet_is_looked_at_and_what_is_not_read_is_said():
    from ontodesk.core import sheets
    places = ["hold shelf", "branch desk", "reading room", "issue desk", "open shelves"]
    head = [["Request no", "Request kind", "What happened"]]
    rows = [[f"R-{i:05d}", "Hold request" if i % 2 else "Fee waiver", f"Request {i} was dealt with at the {places[i % 5]} on day {i}."] for i in range(1, 7001)]
    rows[6500][1] = "Stack request"                  # a kind that first comes up far down the sheet
    rows[6990][2] = "The courier run brought the last item of the season from the lending branch."
    blocks = docs.blocks_of("long.csv", corpus.csv_of(head + rows))
    kinds = next(b for b in blocks if b.get("category"))["rows"]
    assert ["Stack request"] in kinds and len(kinds) == 4                                              # every row decides what the kinds are
    cells = [b for b in blocks if b["kind"] == "text" and "What happened" in b["section"]]
    assert len(cells) == sheets.MAX_CELLS_PER_COLUMN and cells[0]["section"].endswith("row 1") and int(cells[-1]["section"].rsplit(" ", 1)[1]) > 6900      # spread from the first row to the last
    assert blocks[0]["notes"] == ["5,000 of 7,000 different cells of What happened, spread over the sheet"]
    # a sheet within the limits is read whole, and says nothing
    assert docs.blocks_of("requests.csv", corpus.csv_of(corpus.RECORDS))[0]["notes"] == []
    # more columns than are read: said
    wide = [[f"Column {i}" for i in range(sheets.MAX_COLS + 5)], *[[f"value {r} {i}" for i in range(sheets.MAX_COLS + 5)] for r in range(3)]]
    assert docs.blocks_of("wide.csv", corpus.csv_of(wide))[0]["notes"] == [f"only the first {sheets.MAX_COLS} of {sheets.MAX_COLS + 5} columns"]


def _block(text, kind="text", section="", strong=(), rows=None):
    return {"kind": kind, "text": text, "level": None, "page": 1, "section": section, "strong": list(strong), **({"rows": rows} if rows else {})}


def _defined(blocks):
    return {t["name"].lower(): t["definition"] for t in termscan.scan(blocks)["terms"] if t["definition"]}


def test_a_numbered_list_set_like_a_table_is_read_as_a_list():
    blocks = docs._lists_from_tables([_block("", "table", rows=[["1.", "the reader shows a card,"], ["2.", "the desk scans the copy,"], ["3.", "the due date is printed."]]),
                                      _block("", "table", rows=[["Copy", "Shelf"], ["1.", "B 12"]])])
    assert [(b["kind"], b["text"]) for b in blocks[:3]] == [("item", "the reader shows a card,"), ("item", "the desk scans the copy,"), ("item", "the due date is printed.")]
    assert blocks[3]["kind"] == "table" and "rows" not in blocks[0]      # a real table stays one


def test_entries_of_a_list_of_definitions_are_taken_with_their_headword():
    en = _defined([_block("“Reading room pass” a card that lets a visitor use the reading room for one day;", "item", "Part 2 › § 4 Definitions"),
                   _block("Holder of a pass, for the purposes of this policy, means any visitor to whom a reading room pass was issued.", "item", "Part 2 › § 4 Definitions"),
                   _block("“Quiet hours” the hours in which no talking is allowed.", "item", "Opening times")])
    assert en["reading room pass"].startswith("A card that lets a visitor use the reading room")
    assert en["holder of a pass"].startswith("Any visitor to whom")                 # the whole headword, not only its last noun
    assert "quiet hours" not in en                                                # outside a section of definitions a quoted phrase is no headword
    de = _defined([_block("„Sperrung des Ausweises“ die Markierung eines Ausweises mit dem Ziel, weitere Ausleihen zu verhindern;", "item", "§ 3 Begriffsbestimmungen"),
                   _block("Leser im Sinne dieser Ordnung ist jede Person, die einen gültigen Ausweis besitzt.", "item", "§ 3 Begriffsbestimmungen")])
    assert de["sperrung des ausweises"].startswith("Die Markierung eines Ausweises")
    assert de["leser"].startswith("Jede Person, die einen gültigen Ausweis")


def test_a_name_in_bold_that_opens_a_sentence_is_defined_by_what_follows():
    text = ("Closed stacks. The shelves are not open to readers, and staff fetch each volume on request. "
            "Open stacks (OS). Readers walk to the shelves and take the volumes themselves. Note. The stacks are closed on Sundays.")
    got = _defined([_block(text, strong=["Closed stacks", "Open stacks", "Note"])])
    assert got["closed stacks"].startswith("The shelves are not open to readers")
    assert got["open stacks"].startswith("Readers walk to the shelves") and "Sundays" not in got["open stacks"]
    assert "note" not in got
    # bold in the middle of a sentence is emphasis, not a name being defined
    assert "volumes" not in _defined([_block("Readers may take three volumes. Staff fetch them within the hour and keep them ready.", strong=["volumes"])])


def test_a_term_is_defined_by_its_kind_by_being_named_and_by_a_name_in_brackets():
    en = _defined([_block("Overdue notices are letters that remind a reader of volumes not yet returned."),
                   _block("The slip of paper that shows where a volume stands is called a shelf marker or place slip."),
                   _block("This is called a shelf marker by most readers of the branch library."),
                   _block("Late returns are subject to a small charge at the desk of the branch.")])
    assert en["overdue notices"].startswith("Letters that remind a reader")
    assert en["shelf marker"] == "The slip of paper that shows where a volume stands."
    assert len(en) == 2                                                            # "This is called …" names nothing; "are subject to" is no kind
    de = _defined([_block("Der Zettel, der den Platz eines Bandes anzeigt, heißt Stellvertreter."),
                   _block("Als Präsenzbestand werden alle Bände bezeichnet, die den Lesesaal nicht verlassen dürfen."),
                   _block("Die Bände werden am Abend in das Magazin zurückgestellt (Rückstellung) oder für den nächsten Tag bereitgelegt (Vormerkung)."),
                   _block("Mahnungen sind Schreiben, die einen Leser an nicht zurückgegebene Bände erinnern.")])
    assert de["stellvertreter"].startswith("Der Zettel, der den Platz eines Bandes anzeigt")
    assert de["präsenzbestand"].startswith("Alle Bände, die den Lesesaal nicht verlassen")
    assert de["rückstellung"].startswith("Die Bände werden am Abend in das Magazin zurückgestellt")
    assert de["vormerkung"].startswith("Für den nächsten Tag bereitgelegt")
    assert de["mahnungen"].startswith("Schreiben, die einen Leser")


def test_a_web_page_is_read_without_its_furniture_and_citation_marks():
    page = b"""<html><body><nav><a>Home</a> <a>Catalogue search</a></nav>
      <h1>Reading room</h1><p>A <b>reading room</b> is a room where volumes are read on site.<sup class="reference">[3]</sup> It covers 40 m<sup>2</sup>.</p>
      <p>The rule is set out in <i>The Stacks and Their Keepers</i>. Readers follow it.</p>
      <div class="navbox">Branch libraries of the network</div><footer>Last changed in spring</footer></body></html>"""
    blocks = docs.blocks_of("page.html", page)
    text = docs.as_text(blocks)
    assert "on site. It covers 40 m2." in text and "[3]" not in text
    assert "Catalogue search" not in text and "Branch libraries" not in text and "Last changed" not in text
    assert [b["strong"] for b in blocks if b["kind"] == "text"] == [["reading room"], []]      # bold sets a name apart; italics do not
    entry = docs.blocks_of("rules.html", b"<ol><li>(a) <i>Day pass</i> means a card that is valid for one day. See <i>Rules of the House</i>.</li></ol>")
    assert entry[0]["strong"] == ["Day pass"]                                     # italics that open an entry set its term apart; later ones are a title


def test_lists_of_sources_are_not_read_for_terms():
    blocks = [_block("Shelf marks", "heading"), _block("A shelf mark tells where a volume stands. Each shelf mark is unique.", section="Shelf marks"),
              _block("References", "heading"), _block("Ashdown, P. The Vellum Ledger of Quillhaven. Marrowgate Press.", "item", "Shelf marks › References"),
              _block("Further reading", "heading"), _block("Parchment bindings and binding workshops.", "item", "Shelf marks › Further reading")]
    names = {t["name"].lower() for t in termscan.scan(blocks, limit=1000)["terms"]}
    assert "shelf mark" in names and not names & {"vellum ledger", "marrowgate press", "parchment bindings", "binding workshops"}


def test_a_long_phrase_seen_once_and_a_piece_without_its_noun_are_not_offered():
    text = ("The overdue notice is sent after ten days. A second overdue notice follows after twenty days. "
            "The desk keeps a weekly late return summary sheet for the branch. A two-volume set counts as one loan. "
            "The inter-branch courier calls on Mondays.")
    terms = {t["name"].lower(): t for t in termscan.scan([_block(text)], limit=1000)["terms"]}
    assert not terms["overdue notice"]["weak"]                                    # seen twice
    offered = {n for n, t in terms.items() if not t["weak"]}
    assert not any("summary" in n or n.startswith(("weekly", "late return")) for n in offered)      # five words seen once, and its pieces
    assert "inter-branch courier" in offered                                      # a hyphenated word counts as one: two words, not three


def test_a_counter_before_a_definition_and_an_everyday_word_do_not_hide_it():
    en = _defined([_block("(a) Day pass means a card that is valid for the day it was issued on.", "item"),
                   _block("3 A “quiet carrel” refers to a desk with side walls where no talking is allowed.", "text"),
                   _block("A room is any enclosed part of the building that readers may enter."),
                   _block("The room is a place that readers like in the winter months."),
                   _block("Late loan (LL). The volume was due and has not come back. A reminder is sent.", strong=["Late loan (LL"])])
    assert en["day pass"].startswith("A card that is valid")
    assert en["quiet carrel"].startswith("A desk with side walls")
    assert en["room"].startswith("Any enclosed part of the building")              # "A room is any …" defines; "The room is a place …" would not
    assert en["late loan"].startswith("The volume was due")
    assert "LL" in next(t["also"] for t in termscan.scan([_block("Late loan (LL). The volume was due and has not come back.", strong=["Late loan (LL"])])["terms"] if t["name"].lower() == "late loan")
    de = _defined([_block("(2) Unter einer Tageskarte versteht man einen Ausweis, der nur am Tag der Ausstellung gilt.", "item"),
                   _block("Ein Raum ist jeder abgeschlossene Teil des Gebäudes, den Leser betreten dürfen.")])
    assert de["tageskarte"].startswith("Einen Ausweis, der nur am Tag")
    assert de["raum"].startswith("Jeder abgeschlossene Teil")
