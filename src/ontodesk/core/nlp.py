"""Grammar for English and German, from spaCy: which words are nouns, how a sentence hangs together, what a
word's base form is. And how common a word is in ordinary language, from `wordfreq`.

Both are loaded when first needed and kept. Where they are not installed the callers fall back to plain rules."""

from __future__ import annotations

import re
import threading

MODELS = {"en": "en_core_web_md", "de": "de_core_news_md"}
_loaded: dict[str, object] = {}
_lock = threading.Lock()
_zipf_cache: dict[tuple[str, str], float] = {}
_EN = set("the of and to in is that for it as with was on are be by this which or from at an have not but they their has been were will would can may shall must "
          "should each any all when where who whose what there these those its into than then if such only also between within without before after during under".split())
_DE = set("der die das und in den von zu mit sich des auf für ist im dem nicht ein eine als auch es an werden aus er hat dass sie nach wird bei einer um am sind noch wie einem "
          "über einen so zum kann nur oder aber vor zur bis mehr durch man sein wurde sei wenn werden darf je jeder jede jedes ab sowie unter gegen ohne".split())
_WORD = re.compile(r"[A-Za-zÄÖÜäöüß]+")


class Missing(Exception):
    """The language parts are not installed in this copy of the app."""


def available() -> bool:
    try:
        import spacy                                  # noqa: F401
        import wordfreq                               # noqa: F401
    except ImportError:
        return False
    import importlib.util
    return all(importlib.util.find_spec(m) is not None for m in MODELS.values())


def get(lang: str):
    """The spaCy pipeline of a language, loaded once."""
    lang = lang if lang in MODELS else "en"
    with _lock:
        if lang not in _loaded:
            try:
                import spacy
                _loaded[lang] = spacy.load(MODELS[lang])
            except (ImportError, OSError) as err:
                raise Missing(str(err)) from err
        return _loaded[lang]


def language(text: str, default: str = "en") -> str:
    """English or German, told by the small words of the text. Too little text gives the default."""
    words = [w.lower() for w in _WORD.findall(text)]
    en, de = sum(1 for w in words if w in _EN), sum(1 for w in words if w in _DE)
    de += sum(1 for w in words if any(c in w for c in "äöüß"))
    if en + de < 2 or en == de:
        return default
    return "de" if de > en else "en"


def zipf(word: str, lang: str) -> float:
    """How common a word is in ordinary language: about 7 for `the`, 5 for `week`, 3 for `waiver`, 0 for a word never seen."""
    k = (word.lower(), lang)
    if k not in _zipf_cache:
        try:
            from wordfreq import zipf_frequency
            _zipf_cache[k] = zipf_frequency(k[0], lang)
        except Exception:                             # noqa: BLE001  (without the table every word counts as middling)
            _zipf_cache[k] = 4.0
    return _zipf_cache[k]
