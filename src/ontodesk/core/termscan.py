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


def _sentence_case(text: str) -> str:
    text = text.strip()
    text = text[:1].upper() + text[1:]
    return text if not text or text[-1] in ".!?" else text + "."


_STOP_BUT_FINE = {"due", "full", "top", "bottom", "front", "back", "empty", "side", "part", "call", "show", "name", "move"}
_META = {"en": {"term", "expression", "word", "phrase", "definition", "abbreviation"}, "de": {"begriff", "bezeichnung", "ausdruck", "wort", "definition", "abkürzung"}}


def _role(t, lang: str) -> str | None:
    """What a word can be inside a term: its noun, or something that belongs to the noun."""
    if not any(c.isalpha() for c in t.text) or len(t.text) < 2 and not t.text.isupper():
        return None
    low = t.text.lower()
    stop = t.is_stop and low not in _STOP_BUT_FINE
    if t.pos_ in ("NOUN", "PROPN"):
        return None if stop or t.lemma_.lower() in _META[lang] or low in _META[lang] else "noun"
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
    __slots__ = ("key", "lang", "n", "count", "alone", "forms", "where", "sections", "sentences", "also", "definition", "defined_by", "broader", "narrower", "inside", "heads", "pages", "named")

    def __init__(self, key: str, lang: str, n: int):
        self.key, self.lang, self.n = key, lang, n
        self.count = 0                # every time it stands in the text
        self.alone = 0                # of these, the times it is the whole phrase, not a part of a longer one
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


def _units(blocks: list[dict]) -> list[dict]:
    """The pieces of text to parse: a block, or a cell of a table, each knowing where it stands."""
    out = []
    for b in blocks:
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


def scan(blocks: list[dict], limit: int = 200) -> dict:
    """The candidate terms of a document, strongest first, and what was read on the way.

    Raises `nlp.Missing` where the language parts are not installed."""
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
                    while run and _role(run[0], lang) == "mod" and (run[0].lemma_.lower() in _GENERIC_MOD[lang] or run[0].text.lower() in _GENERIC_MOD[lang]):
                        run = run[1:]                 # "the following items", "eine weitere Frist": the describing word says nothing
                    if not run:
                        continue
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
            key = _lookup(found, value, main, whole=True) or _add_plain(found, value, main, b)
            if key:
                found[key].where["category"] += 1
                found[key].forms[value] += 3
                if column and column != key:
                    hints.append((key, column))
    # a table of terms and meanings, and lines that read "Term: meaning"
    for term, meaning, b in _glossary_tables(blocks):
        # the table names the term itself: it is taken as written there, not as the last words of it that the grammar knows
        key = _lookup(found, term, main, whole=True) or _add_plain(found, term, main, b)
        if key:
            found[key].where["glossary"] += 1
            found[key].forms[" ".join(term.split()).strip(" " + _Q)] += 5
            define(key, meaning, "table", True)
    for b in blocks:
        if b["kind"] in ("text", "item"):
            m = _GLOSS_LINE.match(b["text"])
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
    return {"terms": _rank(found, limit), **stats}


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


def _add_plain(found: dict, text: str, lang: str, block: dict) -> str | None:
    """A term the grammar did not see as a phrase but a glossary names: taken as it is written."""
    text = text.strip(" " + _Q)
    key = _key(text)
    if len(key) < 2 or len(text.split()) > 6:
        return None
    f = found.setdefault(key, _Found(key, lang, len(text.split())))
    f.count += 1
    f.alone += 1
    f.forms[text] += 1
    f.sections.add(block.get("section") or "")
    if block.get("page"):
        f.pages.add(block["page"])
    return key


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
    spans = [(a - lead, b - lead, k, w, i, j) for a, b, k, w, i, j in spans]
    strong = unit["glossary"] or bool(unit["strong"])
    body = text.rstrip(".;")
    # 1. "X means …", "Unter X versteht man …"
    for rx in _MEANS[lang]:
        m = rx.match(body)
        if m:
            s = _span_at(spans, m.start("term"), m.end("term"), whole_only=False)
            if s and s[1] >= m.end("term") - 1:
                define(s[2], m.group("definition"), "means", True)
                found[s[2]].where["defined"] += 1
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
        common = s is not None and " " not in s[2] and nlp.zipf(s[2], lang) >= 5.0        # "the result is a …": an everyday word, not a term being defined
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


def _rank(found: dict, limit: int) -> list[dict]:
    scored = []
    for key, f in found.items():
        words = key.split()
        if not words or all(w in _SELF[f.lang] for w in words[-1:]) and f.n == 1 and not f.definition:
            continue
        # how often it stands for itself: all its uses, less the share that belongs to longer phrases that come back themselves
        if f.named >= max(1, f.count * 0.5) and not f.definition:
            continue                                  # the name of an organisation or a place, or a piece of one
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
        scored.append((score, f, why))
    scored.sort(key=lambda x: (-x[0], x[1].key))
    out, names = [], {}
    for score, f, why in scored:
        if score < ASK and not f.definition and not f.also:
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
                    "evidence": evidence, "context": evidence[0]["text"] if evidence else "", "broader": f.broader, "lang": f.lang})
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
