"""Rules that keep what is no term out of the proposals: addresses, names of places and people, dates, a word that
only lives inside longer terms, sentences set in bold, and the ordinary phrases of a section of definitions."""

from ontodesk.core import docs, termscan


def offered(text: str, name: str = "notes.md") -> dict:
    return {t["name"].lower(): t for t in termscan.scan(docs.blocks_of(name, text.encode()))["terms"] if not t["weak"]}


def test_addresses_places_people_and_dates_are_no_terms():
    got = offered("""# Lending rules of the branch

A shelf mark is a code that says where a volume stands. Each shelf mark is printed on the spine.
The rules were written in Vienna by Isaac Newton in March 1998, in the style of the 19th century.
Readers find the form at https://example.org/forms/renewal and at www.example.org/help before a renewal.
A renewal extends a loan. A renewal is possible twice. Every renewal is noted.
""")
    assert "shelf mark" in got and "renewal" in got
    assert not any(bad in name for name in got for bad in ("vienna", "newton", "march", "century", "example", "http", "www"))


def test_a_word_that_only_lives_inside_longer_terms_is_a_piece_of_them():
    text = """# The books of the branch

The loan ledger lists every loan. The loan ledger is kept at the desk. Staff close the loan ledger each evening.
The stock ledger lists the volumes. The stock ledger is checked each year. A new stock ledger is opened in spring.
"""
    got = offered(text)
    assert "loan ledger" in got and "stock ledger" in got and "ledger" not in got
    # where the word also stands by itself, it is a term of its own
    more = offered(text + "\nA ledger is a book of entries. Each ledger has an owner. Every ledger is bound. The ledger stays in the house.\n")
    assert "ledger" in more


def test_german_single_words_are_not_treated_as_pieces():
    got = offered("""# Bücher der Zweigstelle

Das Ausleihbuch verzeichnet jede Ausleihe. Das Ausleihbuch liegt an der Theke. Die Ausleihe wird im Ausleihbuch vermerkt.
Die Ausleihe endet mit der Rückgabe. Jede Ausleihe hat eine Frist.
""")
    assert "ausleihbuch" in got and "ausleihe" in got


def test_a_sentence_in_bold_and_a_pointing_word_are_no_names():
    got = offered("""# Definitions

**Reading pass.** A reading pass is a card that lets a reader use the reading room for one day.

**Courier run.** A courier run is a delivery of volumes between two branches by the evening transport.

**They also serve who stand and wait at the desk.** Staff answer questions about the rules of the house every day.

# Opening hours

It is the place where volumes are read. They are the people who lend them.
""")
    assert got["reading pass"]["definition"] and got["courier run"]["definition"]
    assert not any(name in ("it", "they") or name.startswith("they also") for name in got)


def test_names_must_read_as_names():
    ok = termscan._nameable
    assert ok("On-demand self-service", "en") and ok("Software as a Service", "en") and ok("Reading pass", "en")
    assert ok("Gefährlich", "de") and ok("Einschränkung der Verarbeitung", "de")
    assert not ok("They", "en") and not ok("Perform the work publicly by", "en") and not ok("Fixed shelf. This note covers", "en")
    assert not ok("And the reading room with the", "en") and not ok("Earliest known shelf plan", "en")
    assert not ok("Die Ausleihe endet mit der", "de") and not ok("Er", "de")


def test_ordinary_phrases_of_a_definitions_section_get_no_benefit_from_it():
    got = offered("""# Terms and definitions

**Day locker.** A day locker is a locker that readers empty every evening before the house closes its doors.

**Hold shelf.** A hold shelf is a shelf where reserved volumes wait, apart from a few select reference handbook copies.
""")
    assert "day locker" in got and "hold shelf" in got
    assert "select reference handbook copies" not in got and "few select reference handbook copies" not in got


def test_what_is_written_for_a_machine_is_no_term():
    got = offered("""# Where things are kept

The shelf plan is kept in `plans/shelf_plan.md` and read by `load_plan(name)`. A new shelf plan is drawn each year.
A `due date` is the day a loan ends.
Each due date is printed on the slip. See also STACKS.md and the folder docs/rules/lending.md for the due date rules.

| File | Share read |
|------|------------|
| lending.md | 82% / 79% |
| stacks.md | 70% / 75% |
| fees.md | 67% / 73% |
""")
    assert "due date" in got and "shelf plan" in got
    assert not any(any(c in name for c in "/_()%") or name.endswith(".md") for name in got), sorted(got)
    ok = termscan._nameable
    assert not ok("CHANGELOG.md", "en") and not ok("docs/rules/lending.md", "en") and not ok("load_plan", "en") and not ok("82% / 79%", "en")
    assert ok("Node", "en") and ok("U.S. Copyright Office", "en")


def test_more_kinds_of_phrases_are_seen_in_english():
    got = offered("""# Work at the desk

Loan processing takes a day. Staff do loan processing at the desk, and loan processing ends with a slip.
The main catalogue lists every volume. Readers search the main catalogue first; the main catalogue is open to all.
The renewal term is four weeks. A renewal term can be extended once, and each renewal term is noted.
Staff use the main door once. In this text the term is a word; a technical term is explained where it stands.
""")
    assert "loan processing" in got            # a noun and an -ing word that name an activity together
    assert "main catalogue" in got             # a describing word that says little, but keeps coming back with its noun
    assert "renewal term" in got               # "term" after a noun is the thing itself
    assert "main door" not in got and "technical term" not in got and "term" not in got
