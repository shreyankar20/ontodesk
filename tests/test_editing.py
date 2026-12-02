import difflib
import random

import pytest

from ontodesk.editing import edits as editing
from ontodesk.editing import turtle_cst as cst
from conftest import REAL, XSD, ox_parse

BASE = "http://test.local/doc"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
SKOS = "http://www.w3.org/2004/02/skos/core#"
EX = "http://ex.org/"
LABEL, COMMENT, DEFN = RDFS + "label", RDFS + "comment", SKOS + "definition"


def lit(v, lang="", dt=""):
    return {"lit": {"v": v, "lang": lang, "dt": dt}}


def run(text, *ops, base=BASE):
    return editing.apply_ops(text, base, list(ops), lambda t: ox_parse(t, base))["text"]


def changed_lines(a, b):
    sm = difflib.SequenceMatcher(None, a.splitlines(), b.splitlines(), autojunk=False)
    rem = add = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            rem += i2 - i1
            add += j2 - j1
    return rem, add


OWLAPI = """@prefix : <http://ex.org/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

#################################################################
#    Classes
#################################################################

###  http://ex.org/Invoice
:Invoice rdf:type owl:Class ;
         rdfs:subClassOf :Document ;
         rdfs:comment "A bill."@en ;
         rdfs:label "Invoice"@en ,
                    "Rechnung"@de .


###  http://ex.org/Vendor
:Vendor rdf:type owl:Class ;  # keep me
        rdfs:label "Vendor" .
""".replace("@prefix rdfs:", "@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .\n@prefix rdfs:")


# ---------- parser corpus ----------
@pytest.mark.parametrize("path", REAL, ids=lambda p: p.name)
def test_cst_matches_oxigraph_on_real_files(path):
    text = path.read_text(encoding="utf-8")
    doc = cst.Document(text, BASE)
    ids = [0]
    mine = [t for st in doc.statements for t in st.triples(ids)]
    assert editing.same_graph(mine, ox_parse(text, BASE))
    for st in doc.statements:                      # every statement's own span re-parses to its triples
        if st.kind != "triples":
            continue
        pre = "".join(f"@prefix {k}: <{v}> .\n" for k, v in st.prefixes.items())
        assert editing.same_graph(ox_parse(pre + text[st.start:st.end], st.base), st.triples())


NASTY = '''@prefix ex: <http://ex.org/> .
PREFIX owl: <http://www.w3.org/2002/07/owl#>
@base <http://ex.org/base/> .
ex:a ex:p """multi . line # not a comment
ex:fake ex:p ex:q .""" ; ex:q 'single'@EN-gb , "x"^^ex:dt , 42 , -1.50 , 1.0e3 , true ; ; .
ex:b ex:p ex:c. ex:d ex:p <rel#x> , <> , <#frag> . # trailing
ex:e ex:r [ a owl:Restriction ; owl:onProperty ex:p ; owl:someValuesFrom [ owl:unionOf ( ex:A ex:B ( ) ) ] ] , ( 1 "two" ex:three ) .
[] a owl:AllDisjointClasses ; owl:members ( ex:A ex:B ) .
_:x ex:p _:y . ex:esc\\#x ex:p "q\\"uo\\\\te\\n\\u00e9" .
@prefix ex: <http://other.org/> .
ex:a ex:p ex:redefined .
'''


def test_cst_matches_oxigraph_on_nasty_file():
    doc = cst.Document(NASTY, BASE)
    ids = [0]
    assert editing.same_graph([t for st in doc.statements for t in st.triples(ids)], ox_parse(NASTY, BASE))


def test_rdf_star_is_refused():
    with pytest.raises(cst.Unsupported):
        cst.Document("@prefix ex: <http://ex.org/> .\n<< ex:a ex:b ex:c >> ex:p 1 .", BASE)


# ---------- minimal diffs ----------
def test_replace_label_changes_one_line():
    new = run(OWLAPI, {"op": "replace", "s": EX + "Invoice", "p": LABEL, "old": lit("Invoice", "en"), "new": lit("Supplier invoice", "en")})
    assert changed_lines(OWLAPI, new) == (1, 1)
    assert '         rdfs:label "Supplier invoice"@en ,' in new


def test_add_second_object_copies_alignment():
    new = run(OWLAPI, {"op": "add", "s": EX + "Invoice", "p": LABEL, "o": lit("Facture", "fr")})
    assert '"Rechnung"@de ,\n                    "Facture"@fr .' in new
    assert changed_lines(OWLAPI, new) == (1, 2)


def test_add_new_predicate_is_a_one_line_insertion():
    new = run(OWLAPI, {"op": "add", "s": EX + "Invoice", "p": RDFS + "isDefinedBy_note", "o": lit("n")})
    # sorts before rdfs:label and rdfs:subClassOf, after rdfs:comment -> inserted on its own line
    assert changed_lines(OWLAPI, new) == (0, 1)
    assert '         rdfs:isDefinedBy_note "n" ;\n' in new


def test_add_predicate_to_two_line_block_keeps_comment():
    new = run(OWLAPI, {"op": "add", "s": EX + "Vendor", "p": COMMENT, "o": lit("who sells")})
    assert "# keep me" in new
    assert '        rdfs:comment "who sells" ;\n        rdfs:label "Vendor" .' in new
    assert changed_lines(OWLAPI, new) == (0, 1)


def test_remove_middle_predicate_removes_exactly_one_line():
    new = run(OWLAPI, {"op": "remove", "s": EX + "Invoice", "p": COMMENT, "o": lit("A bill.", "en")})
    assert changed_lines(OWLAPI, new) == (1, 0)


def test_remove_one_of_two_objects():
    new = run(OWLAPI, {"op": "remove", "s": EX + "Invoice", "p": LABEL, "o": lit("Rechnung", "de")})
    assert '         rdfs:label "Invoice"@en .' in new
    new2 = run(OWLAPI, {"op": "remove", "s": EX + "Invoice", "p": LABEL, "o": lit("Invoice", "en")})
    assert '         rdfs:label "Rechnung"@de .' in new2


def test_untouched_blocks_are_byte_identical():
    new = run(OWLAPI, {"op": "replace", "s": EX + "Invoice", "p": LABEL, "old": lit("Rechnung", "de"), "new": lit("Faktura", "de")})
    assert new[new.index("###  http://ex.org/Vendor"):] == OWLAPI[OWLAPI.index("###  http://ex.org/Vendor"):]
    assert new[:new.index(":Invoice rdf:type")] == OWLAPI[:OWLAPI.index(":Invoice rdf:type")]


def test_remove_last_triple_deletes_statement_and_header():
    text = OWLAPI + "\n\n###  http://ex.org/Lonely\n:Lonely rdfs:label \"L\" .\n"
    new = run(text, {"op": "remove", "s": EX + "Lonely", "p": LABEL, "o": lit("L")})
    assert "Lonely" not in new
    assert new.rstrip("\n") == OWLAPI.rstrip("\n")


def test_new_subject_gets_block_at_end_with_header():
    new = run(OWLAPI, {"op": "add", "s": EX + "Brand", "p": LABEL, "o": lit("Brand")})
    assert new.startswith(OWLAPI)
    assert new.endswith('###  http://ex.org/Brand\n:Brand rdfs:label "Brand" .\n')


def test_spread_subject_edit_stays_in_its_block():
    text = OWLAPI + '\n###  http://ex.org/Invoice\n:Invoice rdfs:seeAlso :Vendor .\n\n:Invoice <http://ex.org/note> "n1" .\n'
    new = run(text, {"op": "replace", "s": EX + "Invoice", "p": EX + "note", "old": lit("n1"), "new": lit("n2")})
    assert changed_lines(text, new) == (1, 1) and new.endswith(':Invoice <http://ex.org/note> "n2" .\n')


# ---------- layout preservation ----------
def test_crlf_is_preserved():
    text = OWLAPI.replace("\n", "\r\n")
    new = run(text, {"op": "add", "s": EX + "Invoice", "p": LABEL, "o": lit("Facture", "fr")})
    assert "\n" not in new.replace("\r\n", "")


def test_no_final_newline_is_preserved_on_inline_edit():
    text = OWLAPI.rstrip("\n")
    new = run(text, {"op": "replace", "s": EX + "Vendor", "p": LABEL, "old": lit("Vendor"), "new": lit("Seller")})
    assert not new.endswith("\n")


def test_single_line_statement_style():
    text = '@prefix ex: <http://ex.org/> .\nex:a ex:p "1" ; ex:q "2" .\n'
    assert run(text, {"op": "add", "s": EX + "a", "p": EX + "p", "o": lit("3")}) == \
        '@prefix ex: <http://ex.org/> .\nex:a ex:p "1" , "3" ; ex:q "2" .\n'
    assert run(text, {"op": "remove", "s": EX + "a", "p": EX + "p", "o": lit("1")}) == \
        '@prefix ex: <http://ex.org/> .\nex:a ex:q "2" .\n'


def test_comment_between_objects_survives_removal():
    text = '@prefix ex: <http://ex.org/> .\nex:a ex:p "1" , # why one\n       "2" .\n'
    new = run(text, {"op": "remove", "s": EX + "a", "p": EX + "p", "o": lit("2")})
    assert "# why one" in new


def test_duplicate_statement_removed_everywhere():
    text = '@prefix ex: <http://ex.org/> .\nex:a ex:p "1" , "2" .\nex:a ex:p "1" ; ex:q "3" .\n'
    new = run(text, {"op": "remove", "s": EX + "a", "p": EX + "p", "o": lit("1")})
    assert '"1"' not in new


# ---------- literal writing ----------
@pytest.mark.parametrize("value", ['say "hi"', "back\\slash", "tab\there", "line1\nline2", 'ends with "', "é ünï €", "x" * 5000, ""])
def test_literal_values_round_trip(value):
    new = run(OWLAPI, {"op": "add", "s": EX + "Vendor", "p": COMMENT, "o": lit(value, "en")})
    assert (EX + "Vendor", COMMENT, None, (value, "en", "")) in set(ox_parse(new, BASE))


def test_typed_literals():
    new = run(OWLAPI, {"op": "add", "s": EX + "Vendor", "p": EX + "n", "o": lit("42", dt=XSD + "integer")},
              {"op": "add", "s": EX + "Vendor", "p": EX + "n", "o": lit("042", dt=XSD + "integer")},
              {"op": "add", "s": EX + "Vendor", "p": EX + "n", "o": lit("abc", dt=XSD + "integer")},
              {"op": "add", "s": EX + "Vendor", "p": EX + "b", "o": lit("true", dt=XSD + "boolean")},
              {"op": "add", "s": EX + "Vendor", "p": EX + "d", "o": lit("2026-01-01", dt=XSD + "date")})
    assert "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> ." in new      # declared because it was needed
    assert ' 42 ' in new and '"abc"^^xsd:integer' in new and '"2026-01-01"^^xsd:date' in new


def test_existing_lexical_forms_untouched():
    text = '@prefix ex: <http://ex.org/> .\n@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\nex:a ex:n 042 , "x"^^xsd:string , \'q\'@EN-gb ;\n     ex:l "old" .\n'
    new = run(text, {"op": "replace", "s": EX + "a", "p": EX + "l", "old": lit("old"), "new": lit("new")})
    assert 'ex:n 042 , "x"^^xsd:string , \'q\'@EN-gb ;' in new
    # a value is matched by meaning, not spelling
    new = run(text, {"op": "remove", "s": EX + "a", "p": EX + "n", "o": lit("q", "en-GB")})
    assert "'q'" not in new


# ---------- refusals and verification ----------
def test_remove_missing_statement():
    with pytest.raises(editing.EditError) as e:
        run(OWLAPI, {"op": "remove", "s": EX + "Invoice", "p": LABEL, "o": lit("Nope")})
    assert e.value.code == "not_found"


def test_add_existing_statement():
    with pytest.raises(editing.EditError) as e:
        run(OWLAPI, {"op": "add", "s": EX + "Invoice", "p": LABEL, "o": lit("Invoice", "EN")})
    assert e.value.code == "exists"


def test_axiom_annotated_statement_is_refused():
    text = OWLAPI + '\n[ rdf:type owl:Axiom ; owl:annotatedSource :Vendor ; owl:annotatedProperty rdfs:label ; owl:annotatedTarget "Vendor" ; rdfs:comment "why" ] .\n'
    with pytest.raises(editing.EditError) as e:
        run(text, {"op": "remove", "s": EX + "Vendor", "p": LABEL, "o": lit("Vendor")})
    assert e.value.code == "axiom_annotation"


def test_bad_language_tag_and_iri():
    with pytest.raises(editing.EditError):
        run(OWLAPI, {"op": "add", "s": EX + "Vendor", "p": LABEL, "o": lit("x", "not a tag")})
    with pytest.raises(editing.EditError):
        run(OWLAPI, {"op": "add", "s": EX + "Vendor", "p": "http://ex.org/bad iri", "o": lit("x")})


def test_verify_rejects_a_wrong_result():
    old = ox_parse(OWLAPI, BASE)
    dropped = OWLAPI.replace('rdfs:comment "A bill."@en ;\n', "")
    with pytest.raises(editing.EditError) as e:
        editing.verify(old, ox_parse(dropped, BASE), [], [(EX + "Invoice", LABEL, None, ("x", "", ""))])
    assert e.value.code == "verify_failed"
    blank = OWLAPI + "\n:Invoice rdfs:subClassOf [ rdf:type owl:Restriction ; owl:onProperty :p ; owl:someValuesFrom :A ] .\n"
    twice = blank + ":Invoice rdfs:subClassOf [ rdf:type owl:Restriction ; owl:onProperty :p ; owl:someValuesFrom :A ] .\n"
    with pytest.raises(editing.EditError):
        editing.verify(ox_parse(blank, BASE), ox_parse(twice, BASE), [], [])       # identical anonymous node counted twice
    changed = blank.replace("owl:someValuesFrom :A", "owl:someValuesFrom :B")
    with pytest.raises(editing.EditError):
        editing.verify(ox_parse(blank, BASE), ox_parse(changed, BASE), [], [])


# ---------- real files: remove then re-add every sampled literal ----------
@pytest.mark.parametrize("path", REAL, ids=lambda p: p.name)
def test_real_file_remove_and_readd(path, tmp_path):
    text = (tmp_path / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8") and path.read_text(encoding="utf-8")
    original = ox_parse(text, BASE)
    lits = [t for t in original if t[3] is not None and not t[0].startswith("_:")]
    random.Random(7).shuffle(lits)
    done = 0
    for s, p, _, value in lits[:25]:
        o = {"lit": {"v": value[0], "lang": value[1], "dt": value[2]}}
        try:
            removed = run(text, {"op": "remove", "s": s, "p": p, "o": o})
        except editing.EditError as err:
            assert err.code in ("axiom_annotation", "unsupported_layout"), err.detail
            continue
        rem, add = changed_lines(text, removed)
        assert rem <= max(4, 1 + value[0].count("\n") + 3) and add <= 1, (s, p, rem, add)
        back = run(removed, {"op": "add", "s": s, "p": p, "o": o})
        assert editing.same_graph(ox_parse(back, BASE), original)
        done += 1
    assert done >= 10


def test_label_edit_of_a_term_written_in_several_sections_is_one_line():
    """A term whose statements are spread over sections (class, individual, annotations): only its label line changes."""
    text = next(p for p in REAL if p.name == "shop.ttl").read_text(encoding="utf-8")
    c = "https://example.org/shop#"
    labels = [t for t in ox_parse(text, BASE) if t[0] == c + "Order" and t[1] == LABEL]
    assert labels
    v = labels[0][3]
    new = run(text, {"op": "replace", "s": c + "Order", "p": LABEL,
                     "old": {"lit": {"v": v[0], "lang": v[1], "dt": v[2]}}, "new": lit(v[0] + " (edited)", v[1])})
    assert changed_lines(text, new) == (1, 1)


# ---------- relations between terms (values that are other terms) ----------
OWLNS = "http://www.w3.org/2002/07/owl#"
RDFNS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
SUBCLASS, TYPE = RDFS + "subClassOf", RDFNS + "type"


def iri(x):
    return {"iri": x}


def test_replace_superclass_changes_one_line():
    new = run(OWLAPI, {"op": "replace", "s": EX + "Invoice", "p": SUBCLASS, "old": iri(EX + "Document"), "new": iri(EX + "Record")})
    assert changed_lines(OWLAPI, new) == (1, 1) and "         rdfs:subClassOf :Record ;" in new


def test_add_second_superclass_and_remove_it_again():
    new = run(OWLAPI, {"op": "add", "s": EX + "Invoice", "p": SUBCLASS, "o": iri(EX + "Record")})
    assert "rdfs:subClassOf :Document ,\n                         :Record ;" in new
    assert changed_lines(OWLAPI, new) == (1, 2)
    assert run(new, {"op": "remove", "s": EX + "Invoice", "p": SUBCLASS, "o": iri(EX + "Record")}) == OWLAPI


def test_remove_only_superclass_removes_its_line():
    new = run(OWLAPI, {"op": "remove", "s": EX + "Invoice", "p": SUBCLASS, "o": iri(EX + "Document")})
    assert changed_lines(OWLAPI, new) == (1, 0) and "subClassOf" not in new


def test_add_type_keeps_trailing_comment():
    new = run(OWLAPI, {"op": "add", "s": EX + "Vendor", "p": TYPE, "o": iri(OWLNS + "NamedIndividual")})
    assert "# keep me" in new and "owl:NamedIndividual" in new
    assert (EX + "Vendor", TYPE, OWLNS + "NamedIndividual", None) in set(ox_parse(new, BASE))


def test_new_relation_goes_next_to_relations_not_annotations():
    # the file keeps a term's relations and its annotations in separate blocks, as Protégé writes them
    text = OWLAPI + '\n###  http://ex.org/Invoice\n:Invoice rdfs:comment "second block" ;\n         rdfs:seeAlso "x" .\n'
    new = run(text, {"op": "add", "s": EX + "Invoice", "p": OWLNS + "disjointWith", "o": iri(EX + "Vendor")})
    first_block = new[new.index(":Invoice rdf:type"):new.index("###  http://ex.org/Vendor")]
    assert "owl:disjointWith :Vendor" in first_block
    assert new.endswith('rdfs:seeAlso "x" .\n')


def test_external_and_unprefixed_terms():
    new = run(OWLAPI, {"op": "add", "s": EX + "Invoice", "p": SKOS + "broader", "o": iri("http://other.org/vocab#Paper")},
              {"op": "add", "s": EX + "Invoice", "p": SUBCLASS, "o": iri("http://www.w3.org/ns/dcat#Dataset")})
    assert "@prefix skos: <http://www.w3.org/2004/02/skos/core#> ." in new and "@prefix dcat:" in new
    assert "skos:broader <http://other.org/vocab#Paper>" in new and "dcat:Dataset" in new


def test_relation_refusals():
    with pytest.raises(editing.EditError) as e:
        run(OWLAPI, {"op": "add", "s": EX + "Invoice", "p": SUBCLASS, "o": iri(EX + "Document")})
    assert e.value.code == "exists"
    with pytest.raises(editing.EditError) as e:
        run(OWLAPI, {"op": "remove", "s": EX + "Invoice", "p": SUBCLASS, "o": iri(EX + "Nope")})
    assert e.value.code == "not_found"
    with pytest.raises(editing.EditError):
        run(OWLAPI, {"op": "add", "s": EX + "Invoice", "p": SUBCLASS, "o": iri("_:b1")})
    with pytest.raises(editing.EditError):
        run(OWLAPI, {"op": "add", "s": EX + "Invoice", "p": SUBCLASS, "o": iri("http://bad iri")})
    anon = OWLAPI + "\n:Invoice rdfs:subClassOf [ rdf:type owl:Restriction ; owl:onProperty :p ; owl:someValuesFrom :Document ] .\n"
    new = run(anon, {"op": "remove", "s": EX + "Invoice", "p": SUBCLASS, "o": iri(EX + "Document")})
    assert "owl:someValuesFrom :Document" in new          # the anonymous expression is left alone


@pytest.mark.parametrize("path", REAL, ids=lambda p: p.name)
def test_real_file_relations_remove_and_readd(path):
    text = path.read_text(encoding="utf-8")
    original = ox_parse(text, BASE)
    rels = [t for t in original if t[2] is not None and not t[0].startswith("_:") and not t[2].startswith("_:")]
    random.Random(11).shuffle(rels)
    done = 0
    for s, p, o, _ in rels[:25]:
        try:
            removed = run(text, {"op": "remove", "s": s, "p": p, "o": iri(o)})
        except editing.EditError as err:
            assert err.code in ("axiom_annotation", "unsupported_layout"), err.detail
            continue
        rem, add = changed_lines(text, removed)
        assert rem <= 4 and add <= 1, (s, p, o, rem, add)
        back = run(removed, {"op": "add", "s": s, "p": p, "o": iri(o)})
        assert editing.same_graph(ox_parse(back, BASE), original)
        done += 1
    assert done >= 10
