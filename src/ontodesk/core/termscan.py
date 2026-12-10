"""The terms of a document, found before any language model is asked.

The document comes as blocks (see `docs`). Each is parsed with spaCy, English or German, and four things are read
from it:

  - noun phrases: nouns with what belongs to them ("overdue fee", "gebende Zweigstelle"), counted by base form;
  - definitions the document gives itself: "X means …", "X is a … that …", "Unter X versteht man …",
    a line "X: …", a table of terms and meanings, a name set in quotes as a defined term;
  - other names: an abbreviation with its long form, "also known as", "auch … genannt";
  - what is a kind of what: "X is a Y that …", "Ys such as A, B and C".

Each phrase gets a score: how often it stands for itself (not only inside a longer phrase), how unusual its words
are in ordinary language, and where it stands (a heading, bold, a table header, a definition). What scores well is
a candidate; each keeps the sentences it stands in, with page and section, as evidence. A model, when one is on,
is asked only about candidates the document does not define itself, and sees only their evidence."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from ontodesk.core import nlp
from ontodesk.core.termfind import _initials

KEEP = 1.15                   # a score from which a phrase is offered at all
SURE = 2.6                    # a score from which it is ticked without anyone looking
ASK = 0.55                    # below KEEP and from here: not offered by itself, but worth one line of a question to a model
_GLOSSARY_HEAD = re.compile(r"\b(definitions?|glossary|terms(?: and definitions| used)?|abbreviations|terminology|begriffe|begriffsbestimmungen|glossar|definitionen|abkürzungen|abkürzungsverzeichnis)\b", re.I)
_TERM_COL = ("term", "name", "begriff", "bezeichnung", "abbreviation", "abkürzung", "concept", "word")
_DEF_COL = ("definition", "meaning", "description", "explanation", "bedeutung", "beschreibung", "erläuterung", "erklärung")
_GLOSS_LINE = re.compile(r"^(?P<label>[^\s:–—=][^:–—=]{1,70}?)\s*(?::|\s[–—]\s|\s=\s)\s*(?P<definition>\S.{8,})$")
_ABBR_AFTER = re.compile(r"((?:[A-Za-zÄÖÜäöüß][\w\-]*[ \t]+){0,5}[A-Za-zÄÖÜäöüß][\w\-]*)[ \t]*\([ \t]*([A-ZÄÖÜ][A-ZÄÖÜ0-9&\-]{1,9})[ \t]*\)")
_ABBR_BEFORE = re.compile(r"\b([A-ZÄÖÜ][A-ZÄÖÜ0-9&\-]{1,9})[ \t]*\([ \t]*((?:[A-Za-zÄÖÜäöüß][\w\-]*[ \t]*){1,6})\)")
_Q = "\"“”„‟'‘’«»"
_T = rf"[{_Q}]?(?P<term>[^{_Q},;:()]{{2,70}}?)[{_Q}]?(?: \([^)]{{1,14}}\))?"
# "X means …": the document says what X is. Group `term` is the name, `definition` what it means.
_MEANS = {
    "en": [re.compile(rf"^(?:the (?:term|expression|word) )?(?:an? |the )?{_T},? (?:shall mean|means|is defined as|are defined as|refers to|shall refer to|denotes|is understood (?:as|to mean)|is the term for|stands for)\s+(?P<definition>.{{8,}})$", re.I)],
    "de": [re.compile(rf"^unter (?:einem |einer |dem |der |den |einen )?{_T} (?:versteht man|verstehen wir|wird|werden|ist|sind)\s+(?P<definition>.{{8,}}?)(?: verstanden| zu verstehen)?[.]?$", re.I),
           re.compile(rf"^(?:der begriff |die bezeichnung |der ausdruck )?(?:ein |eine |der |die |das )?{_T} (?:bezeichnet|bedeutet|ist definiert als|wird definiert als|steht für|meint)\s+(?P<definition>.{{8,}})$", re.I)],
}
# In a law or a standard a term is often defined "for the purposes of" the text: the qualifier stands between the term and the verb
_MEANS["en"].append(re.compile(rf"^(?:the (?:term|expression|word) )?(?:an? |the )?{_T},? (?:as used in|for (?:the )?purposes? of|within the meaning of|in the sense of) [^,;:]{{3,60}}?,? "
                               rf"(?:shall mean|means|is|are|includes?|refers to)\s+(?P<definition>.{{8,}})$", re.I))
_MEANS["de"].append(re.compile(rf"^(?:ein |eine |der |die |das )?{_T} im sinne (?:dieses|dieser|des|der|von) [^,;:]{{2,60}}? (?:ist|sind|bedeutet|bezeichnet|umfasst)\s+(?P<definition>.{{8,}})$", re.I))
# In a list of definitions each entry opens with its term in quotes and goes straight on with the meaning: „Empfänger“ eine Stelle, der …
_HEADWORD = re.compile(rf"^[{_Q}](?P<label>[^{_Q}]{{2,90}})[{_Q}]\s*(?:[:–—=]\s*|(?:means|bedeutet|ist|sind|is|are)\s+)?(?P<definition>[^\s{_Q}:–—=].{{8,}})$")
# A name set in bold that opens a paragraph or a sentence, closed by a full stop or a colon, with what it is after it:
# "Private cloud. The infrastructure is run for one organisation." (a run-in heading)
_RUN_IN = re.compile(r"^\s*(?:\((?P<short>[^)]{1,14})\)\s*)?[.:]\s+(?=[A-ZÄÖÜ„“\"(])")
_NOT_A_NAME = re.compile(r"^(?:notes?|hinweise?|examples?|beispiele?|sources?|quellen?|see|siehe|important|wichtig|warning|achtung|tips?|tipps?|caution|vorsicht|figure|abbildung|table|tabelle|"
                         r"summary|zusammenfassung|stand|status|datum|date|version|author|autor|contact|kontakt)$", re.I)
# a name set in quotes inside brackets after what it names: … (the "Supplier"), … (nachfolgend „Auftragnehmer“)
_NAMED = {
    "en": re.compile(rf"\((?:each,? )?(?:hereinafter |hereafter |together,? |collectively,? |individually,? )?(?:referred to as |called )?(?:the |an? )?[{_Q}](?P<term>[^{_Q}]{{2,60}})[{_Q}]\)", re.I),
    "de": re.compile(rf"\((?:im folgenden|im weiteren|nachfolgend|nachstehend|fortan|kurz)(?: auch)?(?: als)?:? (?:der |die |das )?[{_Q}]?(?P<term>[^{_Q})]{{2,60}}?)[{_Q}]?(?: genannt| bezeichnet)?\)", re.I),
}
_ALSO = {
    "en": re.compile(rf"[,(] ?(?:also|otherwise|sometimes|commonly|formerly|often) (?:known|referred to|called)(?: as)? (?:an? |the )?[{_Q}]?(?P<other>[^{_Q},;:().]{{2,50}}?)[{_Q}]?(?=[,;).]|$| is | are )", re.I),
    "de": re.compile(rf"[,(] ?(?:auch|oft|häufig|früher|kurz) (?:als )?[{_Q}]?(?P<other>[^{_Q},;:().]{{2,50}}?)[{_Q}]? (?:genannt|bezeichnet)(?=[,;).]|$| )", re.I),
}
# "X is a Y that …": X opens the sentence (an aside between commas may follow it), then what it is, with its article
_IS_A = {"en": re.compile(r"^(?:an? |the )?(?P<term>[^,;:()]{2,70}?)(?: \([^)]{1,14}\))?(?:, [^,]{3,70},)? (?:is|are) (?P<definition>(?:an?|the|any|one of the) .{10,})$", re.I),
         "de": re.compile(r"^(?:ein |eine |der |die |das )?(?P<term>[^,;:()]{2,70}?)(?: \([^)]{1,14}\))?(?:, [^,]{3,70},)? (?:ist|sind) (?P<definition>(?:ein|eine|einer|der|die|das|jede|jeder|jedes) .{10,})$", re.I)}
# "Xs are Ys that …": a term without an article, said to be a kind of thing and then narrowed down
_IS_KIND = {"en": re.compile(r"^(?P<term>[^,;:()]{2,70}?)(?: \([^)]{1,40}\))? (?:is|are) (?P<definition>.{12,})$", re.I),
            "de": re.compile(r"^(?P<term>[^,;:()]{2,70}?)(?: \([^)]{1,40}\))? (?:ist|sind) (?P<definition>.{12,})$", re.I)}
_NARROWS = {"en": re.compile(r"^,? (?:that|which|who|whose|with|of|for|in|on|relating to|related to|used|consisting|made|where|whereby)\b", re.I),
            "de": re.compile(r"^(?:, (?:die|der|das|den|dem|deren|dessen|welche[rsnm]?|bei|in|mit|für|auf|an|durch)| (?:mit|für|zur|zum|von|des|der|eines|einer|in|bei|aus))\b", re.I)}
# "… is called X", "… heißt X", "… wird als X bezeichnet", "Als X wird … bezeichnet": the name comes after what it names
_CALLED = {
    "en": [re.compile(rf"^(?P<definition>.{{12,}}?),? (?:is|are)(?: also| commonly| often| usually| sometimes| generally)? (?:called|known as|referred to as|termed) (?:an? |the )?[{_Q}]?(?P<term>[^{_Q},;:()]{{2,70}}?)[{_Q}]?$", re.I)],
    "de": [re.compile(rf"^(?P<definition>.{{12,}}?),? (?:heißt|heißen|nennt man)(?: auch)? (?:ein |eine |einen |der |die |das |den )?[{_Q}]?(?P<term>[^{_Q},;:()]{{2,70}}?)[{_Q}]?$", re.I),
           re.compile(rf"^(?P<definition>.{{12,}}?),? (?:wird|werden)(?: auch| oft| häufig| meist)? (?:als )?(?:ein |eine |einen |der |die |das )?[{_Q}]?(?P<term>[^{_Q},;:()]{{2,60}}?)[{_Q}]? (?:bezeichnet|genannt)$", re.I),
           re.compile(rf"^als (?:ein |eine |einen |der |die |das )?[{_Q}]?(?P<term>[^{_Q},;:()]{{2,60}}?)[{_Q}]? (?:wird|werden|bezeichnet man) (?P<definition>.{{12,}})$", re.I)],
}
_NAMING_VERBS = {"called", "known", "referred", "termed", "heißt", "heißen", "nennt", "bezeichnet", "genannt"}
_POINTS_BACK = {"en": re.compile(r"^(?:this|that|these|those|it|they|such|which|he|she|there)\b", re.I), "de": re.compile(r"^(?:dies|diese[rsmn]?|das|es|sie|er|solche[rsmn]?|man|hier|dort)\b", re.I)}
_SUCH_AS = {"en": re.compile(r"^,? ?(?:such as|including|like|for example|e\.g\.|especially|in particular)[,:]? $", re.I),
            "de": re.compile(r"^,? ?(?:wie|wie z\. ?b\.|wie zum beispiel|wie etwa|z\. ?b\.|zum beispiel|beispielsweise|insbesondere|einschließlich|darunter)[,:]? $", re.I)}
_AND = {"en": re.compile(r"^(?:, | and | or |, and |, or )$", re.I), "de": re.compile(r"^(?:, | und | oder | sowie )$", re.I)}
_KIND_OF = {"en": re.compile(r"^(?:kind|type|form|sort|category|class)$", re.I), "de": re.compile(r"^(?:art|form|typ|kategorie|klasse|sorte)$", re.I)}
_DET = {"en": {"a", "an", "the", "any", "each", "every"}, "de": {"ein", "eine", "einer", "eines", "einem", "einen", "der", "die", "das", "des", "dem", "den", "jede", "jeder", "jedes"}}
# words that point at the text itself, not at the subject matter
_SELF = {"en": {"section", "chapter", "page", "table", "figure", "paragraph", "annex", "appendix", "document", "policy", "example", "case", "way", "thing", "part", "number",
                "kind", "type", "sort", "lot", "use", "order", "time", "day", "week", "month", "year", "hour", "date", "end", "start", "result", "purpose", "following", "above", "below", "amount", "length", "place", "people", "person"},
         "de": {"abschnitt", "kapitel", "seite", "tabelle", "abbildung", "absatz", "anhang", "anlage", "dokument", "richtlinie", "beispiel", "fall", "weise", "teil", "anzahl",
                "art", "zeit", "tag", "woche", "monat", "jahr", "stunde", "datum", "ende", "beginn", "ergebnis", "zweck", "folgende", "betrag", "länge", "ort", "person", "werktag", "zustimmung", "auftrag"}}
_GENERIC_MOD = {"en": {"new", "old", "other", "same", "different", "various", "certain", "several", "following", "previous", "next", "last", "first", "second", "further", "additional",
                       "general", "specific", "particular", "main", "whole", "entire", "own", "usual", "normal", "current", "earlier", "later", "original", "possible", "valid",
                       "relevant", "respective", "corresponding", "appropriate", "necessary", "available", "existing", "given", "many", "more", "most", "few", "coming"},
                "de": {"neu", "alt", "ander", "andere", "gleich", "verschieden", "unterschiedlich", "bestimmt", "mehrere", "folgend", "vorherig", "nächst", "letzt", "erst", "zweit", "weiter",
                       "zusätzlich", "allgemein", "besonder", "ganz", "gesamt", "eigen", "üblich", "normal", "aktuell", "früher", "später", "möglich", "gültig", "jeweilig",
                       "entsprechend", "notwendig", "vorhanden", "bestehend", "viel", "meist", "wenig", "kommend", "genannt", "o.g.", "derzeit", "erneut"}}


def _key(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip(" .,;:()" + _Q)


# what counts a paragraph, a list entry or a footnote and stands before its text: "(a) ", "2. ", "b) ", or a bare footnote number before a capital
_COUNTER = re.compile(rf"^\s*(?:\(?(?:\d{{1,3}}|[a-z]{{1,2}}|[ivx]{{1,4}})[.)]|\d{{1,3}})\s+(?=[A-ZÄÖÜ{_Q}(])")


def _uncounted(text: str) -> str:
    return _COUNTER.sub("", text, count=1)


def _sentence_case(text: str) -> str:
    text = text.strip()
    text = text[:1].upper() + text[1:]
    return text if not text or text[-1] in ".!?" else text + "."


_STOP_BUT_FINE = {"due", "full", "top", "bottom", "front", "back", "empty", "side", "part", "call", "show", "name", "move"}
_META = {"en": {"term", "expression", "word", "phrase", "definition", "abbreviation"}, "de": {"begriff", "bezeichnung", "ausdruck", "wort", "definition", "abkürzung"}}


# a file name or path (CHANGELOG.md, docs/design.md) or a name out of a program (blocks_of, max_files): written for a machine, no word of a term
_MACHINE = re.compile(r"^[\w\-]{3,}\.[A-Za-z][A-Za-z0-9]{0,4}$|^[\w.\-]*[/\\][\w./\\\-]*\.[A-Za-z0-9]{1,5}$|^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+$|[(){}\[\]=<>]")


_PATH = re.compile(r"^[\w\-]{3,}\.[A-Za-z][A-Za-z0-9]{0,4}$|^[\w.\-]*[/\\][\w./\\\-]*\.[A-Za-z0-9]{1,5}$|^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+$")


def _written_for_a_machine(t) -> bool:
    """Whether a word is, or is a piece of, a file name, a path or a name out of a program: the grammar cuts
    "docs/rules/lending.md" into pieces, so the whole run of signs without a space is looked at."""
    if _MACHINE.search(t.text):
        return True
    doc, i, j = t.doc, t.i, t.i
    while i > 0 and not doc[i - 1].whitespace_:
        i -= 1
    while j < len(doc) - 1 and not doc[j].whitespace_:
        j += 1
    return i != j and bool(_PATH.match(doc[i:j + 1].text.strip(".,;:!?()[]{}\"'“”„‘’«»")))


def _role(t, lang: str) -> str | None:
    """What a word can be inside a term: its noun, or something that belongs to the noun."""
    if not any(c.isalpha() for c in t.text) or len(t.text) < 2 and not t.text.isupper():
        return None
    low = t.text.lower()
    if t.like_url or t.like_email or "://" in low or low.startswith("www.") or _written_for_a_machine(t):
        return None                                   # an address, a file name or a name out of a program is no word of a term
    stop = t.is_stop and low not in _STOP_BUT_FINE
    if t.pos_ in ("NOUN", "PROPN"):
        if t.lemma_.lower() in _META[lang] or low in _META[lang]:
            # these words speak about the text, not the subject. "term" after a noun is the exception: there it is a span
            # of time or a condition, the thing itself ("renewal term", "lease term")
            return "noun" if lang == "en" and t.lemma_.lower() == "term" and not stop and t.i > 0 and t.doc[t.i - 1].pos_ in ("NOUN", "PROPN") and not t.doc[t.i - 1].is_stop else None
        return None if stop else "noun"
    if lang == "en" and t.tag_ == "VBG" and not stop and any(c.i == t.i - 1 and c.dep_ == "compound" and c.pos_ in ("NOUN", "PROPN") for c in t.children):
        return "noun"                                 # a noun and an -ing word that name an activity together: "load balancing", "incident handling"
    if lang == "en":
        if t.pos_ == "ADJ" or (t.tag_ in ("VBG", "VBN") and t.dep_ in ("amod", "compound")):
            return None if stop else "mod"
    elif t.pos_ == "ADJ" and t.tag_ in ("ADJA", "ADJ"):
        return None if stop else "mod"
    return None


def _word_key(t, lang: str, head: bool) -> str:
    """The base form a word is counted under: a noun in its singular, a describing word as it is written (English)
    or in its base form (German, whose endings change with the case)."""
    low = t.text.lower()
    if t.pos_ in ("NOUN", "PROPN"):
        lemma = t.lemma_.lower() if head else low
        if lang == "de" and head and lemma == low and len(low) > 5:      # a plural the lemmatizer does not know: Leihfristen
            for end in ("en", "n", "e", "s"):
                if low.endswith(end) and nlp.zipf(low[:-len(end)], "de") > nlp.zipf(low, "de") + 0.4:
                    return low[:-len(end)]
        return lemma or low
    if lang == "de":
        lemma = t.lemma_.lower()
        return re.sub(r"(?:e|en|er|es|em)$", "", low) if lemma == low and len(low) > 5 else lemma
    return low


class _Found:
    """All that is known about one phrase."""
    __slots__ = ("key", "lang", "n", "count", "alone", "tail", "forms", "where", "sections", "sentences", "also", "definition", "defined_by", "broader", "narrower", "inside", "heads", "pages", "named")

    def __init__(self, key: str, lang: str, n: int):
        self.key, self.lang, self.n = key, lang, n
        self.count = 0                # every time it stands in the text
        self.alone = 0                # of these, the times it is the whole phrase, not a part of a longer one
        self.tail = 0                 # the times it ends the run of words it stands in: its last word is the noun the whole run is about
        self.forms: Counter = Counter()
        self.where: Counter = Counter()
        self.sections: set = set()
        self.pages: set = set()
        self.sentences: list = []
        self.also: list = []
        self.definition, self.defined_by = "", ""
        self.broader: str | None = None
        self.narrower: list = []
        self.inside: Counter = Counter()
        self.heads: Counter = Counter()
        self.named = 0                # the times it is the name of an organisation, a place or a person, or a piece of one


# sections that list where things come from or where to read on: authors, titles, publishers, links. Nothing in them is a term of the document.
_SOURCES_HEAD = re.compile(r"^\W*(?:\d+(?:\.\d+)*\.?\s+)?(?:references?|notes(?: and references)?|footnotes?|endnotes?|bibliography|works cited|citations?|sources|further reading|external links|see also|"
                           r"literatur(?:verzeichnis|hinweise|angaben)?|einzelnachweise|quellen(?:verzeichnis|angaben)?|weblinks|siehe auch|anmerkungen|fußnoten|belege|nachweise|weiterführende literatur)\W*$", re.I)


def _in_sources(section: str) -> bool:
    return bool(_SOURCES_HEAD.match(section.split(" · ")[0].rsplit(" › ", 1)[-1]))


# ---------------------------------------------------------------- what in a letter or a mail is no content
_MAIL_HEAD = re.compile(r"^\W{0,4}(?P<field>from|to|cc|bcc|sent|date|subject|reply-to|importance|attachments?|von|an|gesendet|datum|betreff|anlagen?|wichtigkeit)\W{0,4}:\W{0,4}\s*(?P<value>.*)$", re.I | re.S)
_GREETING = re.compile(r"^(?:hi|hello|hey|dear|good (?:morning|afternoon|evening)|hallo|guten (?:tag|morgen|abend)|sehr geehrte[rs]?|liebe[rs]?|moin)\b[^.!?]{0,60}[,!:]?$", re.I)
_SIGN_OFF = re.compile(r"^(?:(?:best|kind|warm|with best|with kind)\s+regards|regards|many thanks|thanks(?: and regards| a lot| in advance)?|thank you(?: very much| in advance)?|cheers|sincerely|"
                       r"yours (?:sincerely|faithfully|truly)|best wishes|best|mit freundlichen grü(?:ß|ss)en|(?:viele|beste|liebe|herzliche|freundliche) grü(?:ß|ss)e|mfg|vg|lg|gru(?:ß|ss)|danke(?: und gru(?:ß|ss))?)\b[\s,.!]*", re.I)
_CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|(?:\+|\b00)\d[\d ()./-]{7,}\d|\b(?:tel|phone|mobile|mob|fax|telefon|mobil)\b\.?:?\s*[\d+(]|^\W*(?:e-?mail|web|www)\b\.?:", re.I)
# the note under a mail: it speaks of the mail itself and of who may read it ("confidential" alone is a word of many fields)
_DISCLAIMER = re.compile(r"(?:this|diese)\s+(?:e-?mail|message|nachricht|communication)\b.{0,160}\b(?:confidential|privileged|vertraulich|intended|bestimmt)|\b(?:confidential|privileged|vertraulich)\w*\b.{0,160}\b(?:addressee|recipient|"
                         r"empfänger|adressat)|intended (?:solely |only )?for the (?:addressee|recipient|use of)|if you (?:are not the intended|have received this (?:e-?mail|message))|"
                         r"nicht der (?:richtige|beabsichtigte) (?:adressat|empfänger)|think before you print|caution:? (?:this is an )?external (?:e-?mail|sender|mail)", re.I | re.S)
_QUOTED_MAIL = re.compile(r"^\W*-{2,}\s*(?:original message|forwarded message|ursprüngliche nachricht|weitergeleitete nachricht)|^(?:on|am) .{5,90} (?:wrote|schrieb)\b.{0,60}:?$", re.I)


def _without_noise(blocks: list[dict]) -> list[dict]:
    """A mail or a letter holds lines that are no content: who wrote to whom and when, the greeting, the closing words
    with the name, title, telephone and address under them, the note that the mail is confidential. They are left out
    before terms are looked for. Of "Subject: …" the subject itself is kept. Lines with an address or a telephone
    number and legal notes are left out in any file; the rest only where the file shows the head of a mail."""
    texts = [b for b in blocks if b["kind"] in ("text", "item") and b.get("text")]
    heads = sum(1 for b in texts if (m := _MAIL_HEAD.match(b["text"])) and len(b["text"]) < 300 and m.group("field").lower() not in ("date", "datum", "an", "to", "attachments", "attachment", "anlagen", "anlage"))
    mail = heads >= 2
    out, signature = [], 0
    for b in blocks:
        text = (b.get("text") or "").strip()
        if b["kind"] not in ("text", "item") or not text:
            signature = 0 if b["kind"] == "heading" else signature
            out.append(b)
            continue
        words = len(text.split())
        if _DISCLAIMER.search(text) and words < 200:
            continue
        if _CONTACT.search(text) and words <= 16:
            continue
        if mail:
            m = _MAIL_HEAD.match(text)
            if m and len(text) < 300:
                signature = 0
                if m.group("field").lower() in ("subject", "betreff") and m.group("value").strip():
                    out.append({**b, "text": re.sub(r"^(?:(?:re|aw|fw|fwd|wg)\s*:\s*)+", "", m.group("value").strip(), flags=re.I)})
                continue
            if _QUOTED_MAIL.match(text):
                signature = 0
                continue
            if _GREETING.match(text) and words <= 8:
                signature = 0
                continue
            if _SIGN_OFF.match(text) and words <= 30:
                signature = 8                         # the closing words; what follows is the name and where to reach the person
                continue
            if signature and words <= 12 and not re.search(r"[.!?]\s+\S", text):
                signature -= 1
                continue
            signature = 0
        out.append(b)
    return out


def _units(blocks: list[dict]) -> list[dict]:
    """The pieces of text to parse: a block, or a cell of a table, each knowing where it stands."""
    out = []
    for b in blocks:
        if _in_sources(b.get("section") or "") and b["kind"] != "heading":
            continue
        base = {"page": b.get("page"), "section": b.get("section") or "", "strong": b.get("strong") or [], "glossary": bool(_GLOSSARY_HEAD.search(b.get("section") or ""))}
        if b["kind"] == "table":
            for r, row in enumerate(b.get("rows") or []):
                for cell in row:
                    if cell and len(cell) <= 600 and any(c.isalpha() for c in cell):
                        out.append({**base, "text": cell, "where": "thead" if r == 0 else "category" if b.get("category") else "cell"})
        elif b["text"]:
            out.append({**base, "text": b["text"], "where": "heading" if b["kind"] == "heading" else b["kind"]})
    return out


def _glossary_tables(blocks: list[dict]) -> list[tuple[str, str, dict]]:
    """Rows of a table that lists terms with what they mean: (term, meaning, the block)."""
    out = []
    for b in blocks:
        rows = b.get("rows") or []
        if b["kind"] != "table" or len(rows) < 2 or max(len(r) for r in rows) < 2:
            continue
        head = [c.lower() for c in rows[0]]
        t_col = next((i for i, c in enumerate(head) if any(w in c for w in _TERM_COL)), None)
        d_col = next((i for i, c in enumerate(head) if any(w in c for w in _DEF_COL)), None)
        body = rows[1:]
        if t_col is None or d_col is None:
            # no telling header: a first column of short names beside a column of sentences
            first = [r[0] for r in rows if r and r[0]]
            second = [r[1] for r in rows if len(r) > 1 and r[1]]
            if len(first) >= 3 and len(second) >= 3 and sum(map(len, first)) / len(first) <= 35 and sum(map(len, second)) / len(second) >= 40:
                t_col, d_col, body = 0, 1, rows
            else:
                continue
        for r in body:
            if len(r) > max(t_col, d_col) and 2 <= len(r[t_col]) <= 70 and len(r[d_col]) >= 8 and len(r[t_col].split()) <= 6:
                out.append((r[t_col], r[d_col], b))
    return out


FAINT = 0.2                   # below ASK and from here: nothing by itself, but kept so that several files can speak for it together
MOST_FAINT = 1500


def scan(blocks: list[dict], limit: int = 200, floor: float | None = None, faint: bool = False) -> dict:
    """The candidate terms of a document, strongest first, and what was read on the way.

    Raises `nlp.Missing` where the language parts are not installed."""
    blocks = _without_noise(blocks)
    units = _units(blocks)
    whole = " ".join(u["text"] for u in units[:400])
    main = nlp.language(whole)
    for u in units:
        u["lang"] = nlp.language(u["text"], main) if len(u["text"]) > 60 else main
    found: dict[str, _Found] = {}
    hints: list[tuple[str, str]] = []                 # (narrower key, broader key)
    stats = {"language": main, "words": 0, "sentences": 0, "blocks": len(blocks)}

    def entry(key: str, lang: str, n: int) -> _Found:
        f = found.get(key)
        if f is None:
            f = found[key] = _Found(key, lang, n)
        return f

    def define(key: str, text: str, by: str, strong: bool) -> None:
        f = found.get(key)
        text = " ".join(text.split()).strip(" ;,")
        if f is None or len(text) < 8:
            return
        rank = {"": 0, "is": 1, "named": 1, "line": 2, "means": 3, "table": 3}
        if not f.definition or rank[by] > rank[f.defined_by] or (strong and rank[by] == rank[f.defined_by] and len(text) < len(f.definition)):
            f.definition, f.defined_by = _sentence_case(text)[:420], by

    for lang in ("en", "de"):
        mine = [u for u in units if u["lang"] == lang]
        if not mine:
            continue
        pipe = nlp.get(lang)
        texts = [u["text"].lower() if lang == "en" and u["where"] in ("heading", "thead") and _title_case(u["text"]) else u["text"] for u in mine]
        for u, doc in zip(mine, pipe.pipe(texts, batch_size=64)):
            people = {t.i for e in doc.ents if e.label_ in ("PERSON", "PER") for t in e if all(x.pos_ == "PROPN" for x in e)}
            # a name: what the model marks as an organisation or place and which holds a word ordinary language does not know (Riverbend, Auental)
            names = {t.i for e in doc.ents if e.label_ in ("ORG", "GPE", "LOC", "FAC", "NORP") for t in e if t.pos_ == "PROPN" and nlp.zipf(t.text, lang) < 3.0}
            # a place or a person is a name whatever the word: Venice, Hong Kong, Pacioli
            names |= {t.i for e in doc.ents if e.label_ in ("GPE", "LOC", "PERSON", "PER") for t in e if t.pos_ == "PROPN"}
            # a date, a time or a count is no term: "14th century", "January", "three days"
            names |= {t.i for e in doc.ents if e.label_ in ("DATE", "TIME", "CARDINAL", "ORDINAL", "PERCENT", "MONEY", "QUANTITY") for t in e}
            strong = {_key(s) for s in u["strong"]}
            for sent in doc.sents:
                stats["sentences"] += 1
                stats["words"] += sum(1 for t in sent if t.is_alpha)
                toks = list(sent)
                # runs of words that can form a term; a hyphen between two of them joins them
                runs: list[list] = []
                cur: list = []
                for i, t in enumerate(toks):
                    role = None if t.i in people else _role(t, lang)
                    joiner = t.text in ("-", "–", "/") and cur and i + 1 < len(toks) and not toks[i - 1].whitespace_ and not t.whitespace_ and _role(toks[i + 1], lang)
                    if role:
                        cur.append(t)
                    elif not joiner:
                        if cur:
                            runs.append(cur)
                        cur = []
                if cur:
                    runs.append(cur)
                spans = []                            # (first char, end char, key) of every phrase in this sentence, whole runs first
                for run in runs:
                    while run and _role(run[-1], lang) != "noun":
                        run = run[:-1]                # a term ends in its noun
                    full = run
                    while run and _role(run[0], lang) == "mod" and (run[0].lemma_.lower() in _GENERIC_MOD[lang] or run[0].text.lower() in _GENERIC_MOD[lang]):
                        run = run[1:]                 # "the following items", "eine weitere Frist": the describing word says nothing
                    if not run:
                        continue
                    extra = []
                    if lang == "en" and len(full) == len(run) + 1 and len(full) <= 4:
                        extra.append((full, "generic", " ".join(_word_key(t, lang, k == len(full) - 1) for k, t in enumerate(full))))      # ... unless the two keep coming back together: "general ledger", "main entry"
                    for part, mark, key in extra:
                        f = entry(key, lang, len(key.split()))
                        f.count += 1
                        f.alone += 1
                        f.tail += 1
                        f.forms[doc[part[0].i:part[-1].i + 1].text] += 1
                        f.where[u["where"]] += 1
                        f.where[mark] += 1
                        if _key(doc[part[0].i:part[-1].i + 1].text) in strong:
                            f.where["strong"] += 1
                        if u["glossary"]:
                            f.where["glossary"] += 1
                        f.sections.add(u["section"])
                        if u["page"]:
                            f.pages.add(u["page"])
                        if len(f.sentences) < 14:
                            f.sentences.append((sent.text.strip(), u["page"], u["section"], part[-1].dep_, u["where"], part[0].i - sent.start <= 2))
                        f.heads[part[-1].lemma_.lower()] += 1
                        f.named += any(t.i in names for t in part)
                    run = run[-6:]
                    for j in range(len(run)):
                        if _role(run[j], lang) != "noun":
                            continue
                        for i in range(j + 1):
                            part = run[i:j + 1]
                            if len(part) > 5:
                                continue
                            words = [_word_key(t, lang, k == len(part) - 1) for k, t in enumerate(part)]
                            key = " ".join(words)
                            if len(key) < 3 or (len(part) == 1 and (part[0].is_stop or len(key) < 3)):
                                continue
                            f = entry(key, lang, len(part))
                            is_whole = i == 0 and j == len(run) - 1
                            f.count += 1
                            f.alone += is_whole
                            f.tail += j == len(run) - 1
                            f.forms[doc[part[0].i:part[-1].i + 1].text] += 1
                            f.where[u["where"]] += 1
                            if _key(doc[part[0].i:part[-1].i + 1].text) in strong:
                                f.where["strong"] += 1
                            if u["glossary"]:
                                f.where["glossary"] += 1
                            f.sections.add(u["section"])
                            if u["page"]:
                                f.pages.add(u["page"])
                            if len(f.sentences) < 14:
                                f.sentences.append((sent.text.strip(), u["page"], u["section"], part[-1].dep_, u["where"], part[0].i - sent.start <= 2))
                            if not is_whole:
                                f.inside[" ".join(_word_key(t, lang, k == len(run) - 1) for k, t in enumerate(run))] += 1
                            f.heads[part[-1].lemma_.lower()] += 1
                            f.named += any(t.i in names for t in part)
                            spans.append((part[0].idx - sent.start_char, part[-1].idx + len(part[-1].text) - sent.start_char, key, is_whole, part[0].i, part[-1].i))
                _read_sentence(sent, lang, spans, found, define, hints, u)
        # abbreviations with their long form, over the text of each piece
        for u in mine:
            for m in _ABBR_AFTER.finditer(u["text"]):
                words, short = m.group(1).split(), m.group(2)
                for n in range(len(words) - 1, -1, -1):      # the long form is the fewest last words the abbreviation fits
                    long = " ".join(words[n:])
                    if _abbreviates(long, short):
                        _other_name(found, long, short, lang)
                        break
            for m in _ABBR_BEFORE.finditer(u["text"]):
                if _abbreviates(m.group(2), m.group(1)):
                    _other_name(found, m.group(2).strip(), m.group(1), lang)

    # the values of a column that lists kinds (a status, a type): each is taken as it is written, and is a kind of what the column is called
    for b in blocks:
        rows = b.get("rows") or []
        if b["kind"] != "table" or not b.get("category") or len(rows) < 2:
            continue
        column = _lookup(found, rows[0][0], main, whole=True)
        for row in rows[1:]:
            value = " ".join(row[0].split())
            if not 2 <= len(value) <= 60 or len(value.split()) > 5:
                continue
            key = _lookup(found, value, main, whole=True) or (_add_plain(found, value, main, b) if _nameable(value, main) else None)
            if key:
                found[key].where["category"] += 1
                found[key].forms[value] += 3
                if column and column != key:
                    hints.append((key, column))
    # a table of terms and meanings, and lines that read "Term: meaning"
    for term, meaning, b in _glossary_tables(blocks):
        term = term.strip().rstrip(".:;,")              # "Reading pass." in a table cell is the name "Reading pass"
        # the table names the term itself: it is taken as written there, not as the last words of it that the grammar knows
        key = _lookup(found, term, main, whole=True) or (_add_plain(found, term, main, b) if _nameable(" ".join(term.split()).strip(" " + _Q), main) else None)
        if key:
            found[key].where["glossary"] += 1
            found[key].forms[" ".join(term.split()).strip(" " + _Q)] += 5
            define(key, meaning, "table", True)
    blocks = [b for b in blocks if not _in_sources(b.get("section") or "")]
    for b in blocks:
        if b["kind"] in ("text", "item") and b.get("strong"):
            text, marks = b["text"], []
            for name in dict.fromkeys(x.strip(" .:") for x in b["strong"]):
                at = text.find(name) if name else -1
                while at >= 0:
                    whole = name + ")" if name.count("(") > name.count(")") and text[at + len(name):at + len(name) + 1] == ")" else name      # a bracket the reader cut off
                    if at == 0 or text[:at].rstrip()[-1:] in ".:;!?":      # it opens the paragraph or a sentence
                        marks.append((at, whole))
                    at = text.find(name, at + len(name))
            marks.sort()
            for n, (at, name) in enumerate(marks):
                m = _RUN_IN.match(text[at + len(name):])
                inside = re.match(r"^(?P<long>.*\S)\s*\((?P<short>[^)]{1,14})\)$", name)      # the short form set in bold with the name: "Software as a Service (SaaS)."
                short = inside.group("short") if inside else m.group("short") if m else None
                name = inside.group("long") if inside else name
                if not m or not 1 <= len(name.split()) <= 6 or _NOT_A_NAME.match(name) or (" " not in name and nlp.zipf(name, main) >= 5.0):
                    continue
                rest = text[at + len(marks[n][1]) + m.end():marks[n + 1][0] if n + 1 < len(marks) else len(text)].strip()
                meaning = " ".join(re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ„“\"])", rest)[:2])      # what it is, and one sentence more
                if len(meaning.split()) < 5:
                    continue
                key = _named_term(found, name, main, b)
                if key:
                    found[key].where["defined"] += 1
                    found[key].forms[name] += 5
                    define(key, meaning, "line", True)
                    if short and short not in found[key].also and _key(short) != key:
                        found[key].also.append(short)
    for b in blocks:
        if b["kind"] in ("text", "item") and _GLOSSARY_HEAD.search(b.get("section") or ""):
            m = _HEADWORD.match(_uncounted(b["text"]))
            if m:
                key = _named_term(found, m.group("label"), main, b)
                if key:
                    found[key].where["glossary"] += 1
                    found[key].where["defined"] += 1
                    found[key].forms[" ".join(m.group("label").split())] += 5
                    define(key, m.group("definition"), "table", True)
                continue
        if b["kind"] in ("text", "item"):
            m = _GLOSS_LINE.match(_uncounted(b["text"]))
            if m and len(m.group("label").split()) <= 6:
                label = m.group("label").strip(" " + _Q)
                # "Threshold: none", "Tested by: …" on a form are a field and its value, not a term and its meaning. Outside a
                # section of definitions a line counts only when what follows reads like a definition: it opens with an
                # article or in small letters (a glossary writes "asking for an item …"; a form writes its values with a
                # capital), does not name the label again, has some length and does not end in a colon.
                listed = bool(_GLOSSARY_HEAD.search(b.get("section") or ""))
                meaning = m.group("definition").strip()
                reads_like_one = (bool(re.match(r"^(?:an?|the|any|one|ein|eine|einer|eines|der|die|das|jede[rs]?)\s", meaning, re.I)) or meaning[:1].islower()) \
                    and len(meaning.split()) >= 4 and _key(label) not in _key(meaning) and not meaning.endswith((":", "?"))
                key = _lookup(found, label, main, whole=True)
                if key and not meaning.endswith(":") and len(meaning.split()) >= 3 and (listed or reads_like_one) \
                        and not re.match(r"^(?:note|hinweis|example|beispiel|source|quelle|see|siehe|important|wichtig|warning|achtung|tip|tipp)$", label, re.I):
                    define(key, meaning, "line", listed)

    _fold(found)
    for narrow, broad in hints:
        if narrow in found and broad in found and narrow != broad and found[narrow].broader is None:
            found[narrow].broader = broad
    terms = _rank(found, limit, floor)
    if not faint:
        return {"terms": terms, **stats}
    # the phrases that did not make the list: in short, for a reading of several files, where what is faint in each
    # file may be clear across them
    have = {t["key"] for t in terms}
    rest = [{"key": t["key"], "lang": t["lang"], "name": t["name"], "count": t["count"], "score": t["score"],
             "text": (t["evidence"][0]["text"][:200] if t["evidence"] else ""), "page": t["evidence"][0]["page"] if t["evidence"] else None}
            for t in _rank(found, 100000, FAINT) if t["key"] not in have]
    return {"terms": terms, "faint": rest[:MOST_FAINT], **stats}


def _title_case(text: str) -> bool:
    words = [w for w in re.findall(r"[A-Za-z]{4,}", text)]
    return len(words) >= 1 and sum(w[0].isupper() for w in words) >= max(1, len(words) * 0.6)


def _de_base(key: str) -> str:
    """A German phrase with its last word brought to a form that singular and plural share (Hörbuch, Hörbücher)."""
    *front, last = key.split()
    last = last.replace("ä", "a").replace("ö", "o").replace("ü", "u")
    last = re.sub(r"(?:ern|en|er|e|n|s)$", "", last) if len(last) > 5 else last
    return " ".join([*front, last])


def _fold(found: dict) -> None:
    """One phrase, one entry: German plurals the lemmatizer left alone, and other names that were counted as phrases of their own."""
    groups = defaultdict(list)
    for key, f in found.items():
        if f.lang == "de":
            groups[_de_base(key)].append(key)
    for keys in groups.values():
        if len(keys) < 2:
            continue
        keep = min(keys, key=lambda k: (len(k), -found[k].count))      # the shortest form is the singular
        for k in keys:
            if k != keep:
                _merge_into(found, keep, k)
    for key, f in list(found.items()):
        for other in list(f.also):
            k = _lookup(found, other, f.lang, whole=True)
            if k and k != key and k in found and key in found:
                _merge_into(found, key, k, keep_forms=False)


def _merge_into(found: dict, keep: str, drop: str, keep_forms: bool = True) -> None:
    a, b = found[keep], found.pop(drop)
    if keep_forms:                                    # the same phrase in another form: its uses count; another name's uses do not
        a.count += b.count
        a.alone += b.alone
        a.named += b.named
        a.forms.update(b.forms)
    a.where.update(b.where)
    a.sections |= b.sections
    a.pages |= b.pages
    a.sentences = (a.sentences + b.sentences)[:14]
    a.inside.update(b.inside)
    a.also += [x for x in b.also if x not in a.also]
    if b.definition and not a.definition:
        a.definition, a.defined_by = b.definition, b.defined_by
    a.broader = a.broader or b.broader
    for f in found.values():                          # what pointed at the dropped one points at the kept one
        if drop in f.inside:
            f.inside[keep] += f.inside.pop(drop)
        if f.broader == drop:
            f.broader = keep


def _abbreviates(long: str, short: str) -> bool:
    """`short` abbreviates `long`; a German compound may give several letters (Bestellanforderung, BANF)."""
    if _initials(long, short):
        return True
    letters, want = re.sub(r"[^A-ZÄÖÜ]", "", long.upper()), re.sub(r"[^A-ZÄÖÜ]", "", short.upper())
    if not letters or not want or letters[0] != want[0] or len(want) > max(len(long.split()) + 2, len(long) // 4):
        return False
    at = 0
    for ch in want:
        at = letters.find(ch, at) + 1
        if at == 0:
            return False
    return True


def _lookup(found: dict, text: str, lang: str, whole: bool = False) -> str | None:
    """The phrase a piece of text names: by its words as they are, or by any written form seen for a phrase."""
    want = _key(re.sub(rf"^(?:{'|'.join(sorted(_DET[lang] | _DET['en'] | _DET['de'], key=len, reverse=True))})\s+", "", text.strip(), flags=re.I))
    if not want:
        return None
    if want in found:
        return want
    best = None
    for key, f in found.items():
        if any(_key(form) == want for form in f.forms):
            if best is None or f.count > found[best].count:
                best = key
    if best or whole:
        return best
    # the longest phrase that ends the text: "a valid hold request" names "hold request"
    for key, f in sorted(found.items(), key=lambda kv: -len(kv[0])):
        if any(want.endswith(" " + _key(form)) for form in f.forms):
            return key
    return None


def _add_plain(found: dict, text: str, lang: str, block: dict, words: int = 6) -> str | None:
    """A term the grammar did not see as a phrase but a glossary names: taken as it is written."""
    text = text.strip(" " + _Q)
    key = _key(text)
    if len(key) < 2 or len(text.split()) > words:
        return None
    f = found.setdefault(key, _Found(key, lang, len(text.split())))
    f.count += 1
    f.alone += 1
    f.tail += 1
    f.forms[text] += 1
    f.sections.add(block.get("section") or "")
    if block.get("page"):
        f.pages.add(block["page"])
    return key


_FINITE = {"en": {"VBZ", "VBP", "VBD", "MD"}, "de": {"VVFIN", "VAFIN", "VMFIN"}}
_NO_START = {"CCONJ", "SCONJ", "PRON", "ADP", "AUX", "INTJ", "PUNCT", "SYM"}
_NO_END = {"CCONJ", "SCONJ", "PRON", "ADP", "AUX", "PART", "DET", "PUNCT", "SYM"}


def _nameable(text: str, lang: str) -> bool:
    """Whether words can be the name of a term at all, by their grammar: no sentence or piece of one (no verb in a
    personal form, nothing after a full stop), nothing that opens with a joining or pointing word or a superlative,
    and nothing that ends in a word that only leads on to the next ("… with the", "… provides an")."""
    if re.search(r"(?:[^\W\d_]{3,}|\))[.!?]\s+\S", text) or len(text.split()) > 7 or any(_MACHINE.search(w) for w in text.split()) or not re.search(r"[^\W\d_]{2}", text):
        return False                                  # more than one sentence, something written for a machine, or figures only
    doc = nlp.get(lang)(text)
    words = [t for t in doc if not t.is_space]
    if not words:
        return False
    first, last = words[0], words[-1]
    joined = "-" in text.split()[0]                   # "On-demand self-service": the first word is one word, whatever its parts are
    if (first.pos_ in _NO_START and not joined) or last.pos_ in _NO_END or (first.pos_ == "DET" and len(words) == 1):
        return False
    if lang == "en" and first.tag_ in ("JJS", "RBS"):
        return False
    return not any(t.tag_ in _FINITE[lang] for t in words)


def _named_term(found: dict, text: str, lang: str, unit: dict) -> str | None:
    """The phrase a document names outright (the headword of a definition): the phrase the grammar saw, or else the
    words as they are written. A term with "of" or a genitive inside (Einschränkung der Verarbeitung) is only got this way."""
    text = re.sub(rf"^(?:{'|'.join(sorted(_DET[lang], key=len, reverse=True))})\s+", "", " ".join(text.split()).strip(" " + _Q), flags=re.I)
    if not re.search(r"(?:^|[\s.])[A-ZÄÖÜ]\.$", text):
        text = text.rstrip(".:;,")                    # "Software as a Service (SaaS)." names "Software as a Service (SaaS)"; "U.S." keeps its stop
    if not 2 <= len(text) <= 90 or len(text.split()) > 7 or not any(c.isalpha() for c in text):
        return None
    known = _lookup(found, text, lang, whole=True)
    if known:
        return known
    if not _nameable(text, lang):
        return None                                   # not written as a name: a sentence in bold, a line of a list
    return _add_plain(found, text, lang, {"section": unit.get("section"), "page": unit.get("page")}, words=7)


def _other_name(found: dict, long: str, other: str, lang: str) -> None:
    key = _lookup(found, long, lang)
    other = other.strip(" " + _Q)
    if key and _key(other) != key and other not in found[key].also and 2 <= len(other) <= 60:
        found[key].also.append(other)


def _span_at(spans: list, start: int, end: int, whole_only: bool = True):
    """The phrase that fills the characters from start to end (leading articles aside), longest first."""
    best = None
    for s in spans:
        if s[0] >= start and s[1] <= end and (s[3] or not whole_only):
            if best is None or (s[1] - s[0]) > (best[1] - best[0]):
                best = s
    return best


def _read_sentence(sent, lang: str, spans: list, found: dict, define, hints: list, unit: dict) -> None:
    """What one sentence says about its terms: a definition, another name, a kind-of."""
    text = sent.text.strip()
    lead = len(sent.text) - len(sent.text.lstrip())
    if sent.start == 0:                               # "(a) Day pass means …", "1 An overdue item is …": the counter is not part of the sentence
        counter = _COUNTER.match(text)
        if counter:
            lead, text = lead + counter.end(), text[counter.end():]
    spans = [(a - lead, b - lead, k, w, i, j) for a, b, k, w, i, j in spans]
    strong = unit["glossary"] or bool(unit["strong"])
    body = text.rstrip(".;")
    # 1. "X means …", "Unter X versteht man …"
    for rx in _MEANS[lang]:
        m = rx.match(body)
        if m:
            s = _span_at(spans, m.start("term"), m.end("term"), whole_only=False)
            # the phrase must be the whole of what is named: of "Besitzer von Abfällen" the grammar sees only the two nouns
            key = s[2] if s and s[1] >= m.end("term") - 1 and s[0] - m.start("term") <= 1 else _named_term(found, m.group("term"), lang, unit)
            if key:
                define(key, m.group("definition"), "means", True)
                found[key].where["defined"] += 1
            break
    # 2. … (the "Supplier"): the name stands for what comes before the brackets
    for m in _NAMED[lang].finditer(text):
        term = m.group("term").strip()
        key = _lookup(found, term, lang, whole=True)
        if key is None and 2 <= len(term) <= 60:
            key = _key(term)
            f = found.setdefault(key, _Found(key, lang, len(term.split())))
            f.count += 1
            f.alone += 1
            f.forms[term] += 1
            f.sections.add(unit["section"])
        before = text[:m.start()].strip(" ,;")
        before = re.split(r"(?<=[.;:])\s", before)[-1]
        if key and len(before) >= 8:
            define(key, before, "named", False)
            found[key].where["defined"] += 1
    # 3. "X, also known as Z"
    for m in _ALSO[lang].finditer(text):
        s = next((s for s in sorted(spans, key=lambda s: -(s[1] - s[0])) if s[3] and s[1] <= m.start() + 1 and m.start() - s[1] <= 2), None)
        other = re.sub(rf"^(?:{'|'.join(_DET[lang])})\s+", "", m.group("other").strip(), flags=re.I)
        if s and _key(other) != s[2] and other not in found[s[2]].also:
            found[s[2]].also.append(other)
    # 4. "X is a Y that …": the sentence opens with the term, and says what kind of thing it is
    m = _IS_A[lang].match(body)
    if m and not text.endswith("?"):
        s = _span_at(spans, m.start("term"), m.end("term"))
        rest = m.group("definition")
        # "the result is a …": an everyday word, not a term being defined. "An event is any …" speaks of the kind of thing as such, and does define it.
        generic = bool(re.match(r"^(?:an?|ein|eine)\s", text, re.I))
        common = s is not None and " " not in s[2] and nlp.zipf(s[2], lang) >= 5.0 and not generic
        if s and s[0] == m.start("term") and s[1] == m.end("term") and not common and len(rest.split()) >= 5:
            define(s[2], rest, "is", strong)
            found[s[2]].where["defined"] += 1
            after = sorted((x for x in spans if x[3] and x[0] >= m.start("definition")), key=lambda x: x[0])
            if after:
                broad = after[0]
                if _KIND_OF[lang].match(broad[2]) and len(after) > 1:      # "is a kind of Y": Y is the broader term
                    broad = after[1]
                if broad[2] != s[2] and broad[0] - m.start("definition") <= 12:
                    hints.append((s[2], broad[2]))
    # 4b. "Adverse events are events with a bad outcome": no article, but a kind of thing (a phrase of its own) that is then narrowed down
    k = None if m else _IS_KIND[lang].match(body)
    if k and not text.endswith("?"):
        s = _span_at(spans, k.start("term"), k.end("term"))
        kind = next((x for x in sorted(spans, key=lambda x: (x[0], -x[1])) if x[3] and 0 <= x[0] - k.start("definition") <= 20), None)
        common = s is not None and " " not in s[2] and nlp.zipf(s[2], lang) >= 5.0
        if s and kind and s[0] == k.start("term") == 0 and s[1] == k.end("term") and not common and kind[2] != s[2] and _NARROWS[lang].match(body[kind[1]:kind[1] + 30]):
            define(s[2], k.group("definition"), "is", strong)
            found[s[2]].where["defined"] += 1
            hints.append((s[2], kind[2]))
    # 4c. "… is called X": what stands before the verb is what X means; X must be a phrase the grammar saw
    for rx in _CALLED[lang]:
        c = rx.match(body)
        if not c:
            continue
        # what is named is the subject of the naming verb, with all that hangs on it; where the grammar finds none, the words before the verb
        verb = next((t for t in sent if t.lower_ in _NAMING_VERBS), None)
        subject = next((x for h in (verb, verb.head if verb is not None else None) if h is not None for x in h.children if x.dep_ in ("nsubj", "nsubjpass", "sb")), None)
        if subject is not None and subject.right_edge.i - subject.left_edge.i >= 2:
            meaning = sent.doc[subject.left_edge.i:subject.right_edge.i + 1].text
        else:
            meaning = c.group("definition")
        meaning = re.sub(r"\s+(?:bezeichnet|genannt)\b", "", meaning).strip(" ,")
        names = [n.strip() for n in re.split(r" (?:or|oder|bzw\.) ", c.group("term")) if n.strip()]
        key = _lookup(found, re.sub(rf"^(?:{'|'.join(_DET[lang])})\s+", "", names[0], flags=re.I), lang, whole=True) if names else None
        if key and len(meaning.split()) >= 3 and not _POINTS_BACK[lang].match(meaning) and _key(meaning) != key:
            define(key, meaning, "is", strong)
            found[key].where["defined"] += 1
            for other in names[1:]:
                other = re.sub(rf"^(?:{'|'.join(_DET[lang])})\s+", "", other, flags=re.I)
                if _key(other) != key and other not in found[key].also and len(other) <= 60:
                    found[key].also.append(other)
        break
    # 4d. "… in ein Buch eingetragen (Bandkatalog)": a name in brackets right after a verb names what the clause describes
    toks = list(sent)
    for i, t in enumerate(toks):
        if t.text != "(" or i == 0 or toks[i - 1].pos_ not in ("VERB", "AUX"):
            continue
        j = next((n for n in range(i + 1, min(i + 6, len(toks))) if toks[n].text == ")"), None)
        if j is None or j == i + 1:
            continue
        inner = toks[i + 1:j]
        name = sent.doc[inner[0].i:inner[-1].i + 1].text
        if (len(name) < 4 or name.isupper() or inner[-1].pos_ not in ("NOUN", "PROPN") or any(x.pos_ in ("CCONJ", "VERB", "AUX", "ADP", "NUM", "PUNCT") and x.text != "-" for x in inner)
                or (lang == "de" and not inner[-1].text[:1].isupper())):
            continue
        clause = sent.text[:t.idx - sent.start_char]
        clause = re.sub(r"^\s*(?:,|;)?\s*(?:or|and|oder|und|sowie)\s+", "", clause[clause.rfind(")") + 1:]).strip(" ,;")
        if len(clause.split()) < 4:
            continue
        key = _named_term(found, name, lang, unit)
        if key:
            define(key, clause, "named", False)
            found[key].where["defined"] += 1
    # 5. "Ys such as A, B and C"
    whole = sorted((s for s in spans if s[3]), key=lambda s: s[0])
    for n, y in enumerate(whole[:-1]):
        gap = text[y[1]:whole[n + 1][0]]
        if not _SUCH_AS[lang].match(gap):
            continue
        items = [whole[n + 1]]
        for k in range(n + 2, len(whole)):
            if _AND[lang].match(text[items[-1][1]:whole[k][0]]):
                items.append(whole[k])
            else:
                break
        for it in items:
            hints.append((it[2], y[2]))


def _name(f: _Found) -> str:
    """How the phrase is written: the form seen most, in the singular where the text has it."""
    forms = f.forms.most_common()
    head = f.key.split()[-1] if f.key else ""
    singular = [(form, n) for form, n in forms if form.lower().split()[-1:] == [head] or form.lower().endswith(head)]
    best = (singular or forms)[0][0] if forms else f.key
    best = " ".join(best.split())
    if f.lang == "en" and best.lower() == best or (best[:1].islower() and " " in best):
        best = best[:1].upper() + best[1:]
    return best[:1].upper() + best[1:] if best[:1].islower() and f.lang == "de" else best


def _specific(f: _Found) -> float:
    """How far the words of a phrase are from ordinary language: 0 for the commonest words, above 1 for rare ones."""
    words = f.key.split()
    each = [min(1.3, max(0.0, (5.7 - nlp.zipf(w, f.lang)) / 2.6)) for w in words]
    return sum(each) / len(each) if each else 0.0


def _rank(found: dict, limit: int, floor: float | None = None) -> list[dict]:
    scored = []
    for key, f in found.items():
        words = key.split()
        if not words or all(w in _SELF[f.lang] for w in words[-1:]) and f.n == 1 and not f.definition:
            continue
        # how often it stands for itself: all its uses, less the share that belongs to longer phrases that come back themselves
        if f.named >= max(1, f.count * 0.5) and not f.definition:
            continue                                  # the name of an organisation or a place, or a piece of one
        if f.where["generic"] and f.count < 2 and not f.definition and not f.also and not f.where["strong"]:
            continue                                  # words that stand together once: a free combination, not a term
        longer = [(k, found[k].count) for k in f.inside if k in found and found[k].count >= 2]
        own = f.count - (sum(n for _, n in longer) / len(longer) if longer else 0)       # C-value: less the average use of the longer phrases it is part of
        own = max(0.0, own)
        if f.count - sum(f.inside.values()) <= 0 and f.inside and not longer:
            own = 0.5 * f.count                       # only ever inside one-off longer phrases: which of the two is the term is open
        spec = _specific(f)
        base = math.log2(f.n + 1) * own * (0.12 + spec)
        boost = 0.0
        why = []
        if f.definition:
            boost += 6
            why.append("the document defines it")
        if f.also:
            boost += 3.5
            why.append("has another name: " + ", ".join(f.also[:2]))
        if f.where["heading"] and f.count > f.where["heading"]:
            boost += 1.4
            why.append("in a heading")
        if f.where["strong"]:
            boost += 2.4
            why.append("in bold")
        if f.where["thead"]:
            boost += 2.4
            why.append("heads a table column")
        if f.where["category"]:
            boost += 2.4
            why.append("listed as a value of a column")
        if f.where["glossary"]:
            boost += 1.0
        spread = len(f.sections)
        if spread >= 2:
            boost += 0.35 * min(4, spread - 1)
        if f.count >= 2:
            why.append(f"{f.count} times" + (f" in {spread} sections" if spread >= 2 else ""))
        score = base + boost * (0.45 + min(1.0, spec))
        if f.n == 1 and words[0] in _SELF[f.lang] and not f.definition:
            continue
        if words[-1] in _SELF[f.lang] and not f.definition and not f.also and f.count < 3:
            score *= 0.4                              # "the next working day", "in den meisten Fällen"
        if f.where["heading"] and f.count == f.where["heading"] and f.n == 1 and not f.definition:
            score *= 0.4                              # a word that stands in a heading only: "Borrowing", "Ablauf"
        if not f.definition and not f.also:
            # How much a phrase has to show for itself grows with its length. Measured on real documents: of the phrases of
            # three words and more that stand once and are not set apart, about one in fifty is a term; of German phrases
            # of two words (a describing word and a noun: the language forms its terms as one word), about as few.
            # in a section of definitions every term is listed once by design: how often it stands says nothing there
            apart = f.where["strong"] or f.where["heading"] or f.where["thead"] or f.where["category"] or f.where["glossary"]
            if f.forms and len(f.forms.most_common(1)[0][0].split()) >= (2 if f.lang == "de" else 3) and not (f.where["strong"] or f.where["heading"] or f.where["thead"] or f.where["category"]):
                # In a section of definitions the terms defined are listed once by design. The other phrases of those
                # definitions are ordinary text, and standing in such a section says nothing for them: for a German phrase
                # of two words and more, for an English one of three and more (measured: an English pair of words used
                # once in a definition is a term about as often as not, so it keeps the benefit of the doubt).
                apart = 0
            if f.tail == 0 and f.alone == 0:
                score *= 0.3                          # never the end of its run of words: a piece that lacks the noun the run is about
            length = len(f.forms.most_common(1)[0][0].split()) if f.forms else f.n      # as written: "multi-tenant model" is two words
            if f.count == 1 and not apart:
                if length >= 3:
                    score *= 0.35
                elif length == 2:
                    score *= (0.35 if f.alone == 0 else 1.0) * (0.5 if f.lang == "de" and spec < 1.1 else 1.0)      # rare words on both sides keep it: "einspurige Kraftfahrzeuge"
                elif f.alone and spec >= 1.0:
                    score *= 1.25                     # one rare word standing by itself: in German usually a compound, and those are the terms
        scored.append((score, f, why, own, spec))
    # An English word that the document uses almost only inside longer phrases which are terms themselves is a piece of
    # those terms, not a term of its own: "infrastructure" beside "cloud infrastructure" and "infrastructure as a service".
    # (German writes such terms as one word; there the single word is the term.)
    offered = {f.key for score, f, *_ in scored if score >= KEEP or f.definition or f.also}
    again = []
    for score, f, why, own, spec in scored:
        if f.lang == "en" and f.n == 1 and not f.definition and not f.also and not f.where["strong"] and f.inside:
            held = sum(n for run, n in f.inside.items() if run in offered)
            if held >= 0.5 * f.count and f.alone <= 0.2 * f.count:      # at least half its uses inside such terms, at most a fifth by itself
                score *= 0.3
        again.append((score, f, why, own, spec))
    scored = again
    scored.sort(key=lambda x: (-x[0], x[1].key))
    out, names = [], {}
    for score, f, why, own, spec in scored:
        if score < (ASK if floor is None else floor) and not f.definition and not f.also:
            continue
        name = _name(f)
        # the sentences that say most: a defining one first, then where it is the subject, from different sections
        seen, evidence = set(), []
        # the sentence that defines it first; then those that open with it or have it as their subject (they are about it); then by a middling length
        order = sorted(f.sentences, key=lambda s: (0 if f.definition and f.definition[:30].rstrip(".").lower() in s[0].lower() else 1, 0 if s[5] else 1,
                                                   0 if s[3] in ("nsubj", "sb", "nsubjpass") else 1, abs(len(s[0]) - 140)))
        for text, page, section, _, where, _early in order:
            if text in seen or (where in ("thead", "cell", "heading") and len(order) > 1 and len(text) < 40):
                continue
            seen.add(text)
            evidence.append({"text": text[:300], "page": page, "section": section})
            if len(evidence) == 3:
                break
        names[f.key] = name
        out.append({"key": f.key, "name": name, "also": f.also[:6], "count": f.count, "sections": len(f.sections), "pages": sorted(f.pages)[:8], "score": round(score, 2),
                    "sure": bool(score >= SURE or f.definition), "weak": bool(score < KEEP and not f.definition and not f.also), "why": why, "definition": f.definition, "origin": "document" if f.definition else "",
                    "evidence": evidence, "context": evidence[0]["text"] if evidence else "", "broader": f.broader, "lang": f.lang,
                    "words": f.n, "own": round(own, 2), "specific": round(spec, 2), "alone": f.alone, "tail": f.tail, "marks": sorted(k for k, v in f.where.items() if v and k in ("heading", "strong", "thead", "category", "glossary", "defined"))})
        if len(out) >= limit:
            break
    kept = {t["key"] for t in out}
    for t in out:
        t["broader"] = names.get(t["broader"]) if t["broader"] in kept else None
    by_broader = defaultdict(list)
    for t in out:
        if t["broader"]:
            by_broader[t["broader"]].append(t["name"])
    for t in out:
        t["narrower"] = by_broader.get(t["name"], [])[:12]
    return out
