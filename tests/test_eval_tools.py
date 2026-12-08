"""The measuring script's own parts: how terms are compared, how a wrong proposal is sorted, and the gate."""
from tests.eval import run


def test_terms_are_compared_without_endings_and_hyphens():
    assert run.key("Computing resources", "en") == run.key("computing resource", "en")
    assert run.key("Libraries", "en") == run.key("library", "en")
    assert run.key("On-demand self-service", "en") == run.key("on demand self service", "en")
    assert run.key("classes", "en") == run.key("class", "en") != run.key("clas", "en")
    assert run.key("Rechtsgüter", "de") == run.key("Rechtsgut", "de")
    assert run.key("personenbezogenen Daten", "de") == run.key("personenbezogene Daten", "de")


def test_a_wrong_proposal_is_sorted_by_what_went_wrong():
    forms = [["loan", "period"], ["shelf", "mark"], ["reader"]]
    kind = lambda name: run.kind_of_wrong(name, "en", forms)      # noqa: E731
    assert kind("Doi:10.1086/619792") == "reference or number"
    assert kind("Usual loan period") == "term with extra words"
    assert kind("Shelf") == "piece of a term"
    assert kind("Week") == "everyday word"
    assert kind("Colophon") == "other"


def test_the_gate_turns_down_a_change_that_helps_the_total_but_hurts_one_document():
    row = lambda i, found, right, share: {"id": i, "set": "work", "lang": "en", "kind": "law", "found": found, "right": right, "f1": 2 * found * right / (found + right),      # noqa: E731
                                          "meaning_share": share, "need": 10, "in_text": 10, "candidate": 9, "hit": 8, "n": 20, "defined": 4, "meaning": 2}
    before = [row("a", 0.6, 0.5, 0.5), row("b", 0.6, 0.5, 0.5)]
    base = {"documents": {r["id"]: run.slim(r) for r in before}, "total": {"work": run.total(before)}}
    assert run.check(before, base) == ["work set: the total did not rise (52.3 → 52.3)"]
    better = [row("a", 0.7, 0.6, 0.75), row("b", 0.61, 0.5, 0.5)]
    assert run.check(better, base) == []
    lopsided = [row("a", 0.9, 0.9, 1.0), row("b", 0.5, 0.5, 0.5)]
    assert run.check(lopsided, base) == []                                        # of ten terms, one may go: that is ten points
    worse = [row("a", 0.9, 0.9, 1.0), row("b", 0.4, 0.5, 0.5)]
    assert run.check(worse, base) == ["b: terms found fell from 60% to 40%"]      # two terms may not
