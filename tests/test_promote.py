"""From the vocabulary to an ontology: terms become classes or properties, the taxonomy the class hierarchy."""
import io

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from ontodesk.core import promote, store, taxonomy, vocab_export
from ontodesk.main import app

H = {"X-OntoDesk": "1"}
PROV = URIRef("http://www.w3.org/ns/prov#wasDerivedFrom")


@pytest.fixture
def client(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(root), [], str(tmp_path / "state"))
    yield TestClient(app)
    store.configure(None, [], str(tmp_path / "state"))


def _add(client, **terms):
    return {n.replace("_", " "): client.post("/api/vocab/terms", json={"label": n.replace("_", " "), "definition": d}, headers=H).json()["iri"] for n, d in terms.items()}


def test_terms_become_classes_and_properties_with_the_tree_as_class_hierarchy_and_a_link_back(client):
    t = _add(client, Fee="A sum of money a reader owes the library.", Overdue_fee="A fee for a volume returned late.", Due_date="The date on which a volume has to be back.",
             Reading_room="A room where volumes are read on site.", Library="A place that lends volumes.")
    taxonomy.move([t["Overdue fee"]], t["Fee"])
    taxonomy.move([t["Reading room"]], t["Library"])                               # a part, not a kind: the person will untick it
    plan = client.post("/api/vocab/ontology/plan", json={}, headers=H).json()
    kinds = {r["label"]: r["kind"] for r in plan["terms"]}
    assert kinds == {"Due date": "data", "Fee": "class", "Library": "class", "Overdue fee": "class", "Reading room": "class"}      # a value is proposed as a property
    assert plan["namespace"] == "https://example.org/ontology#" and plan["newName"] == "ontology.ttl" and plan["files"] == []
    assert next(r for r in plan["terms"] if r["label"] == "Overdue fee")["broader"]["label"] == "Fee"
    done = client.post("/api/vocab/ontology", json={"items": [{"iri": r["iri"], "kind": r["kind"]} for r in plan["terms"]],
                                                     "pairs": [{"child": t["Overdue fee"], "parent": t["Fee"]}], "target": {"new": "ontology.ttl", "namespace": plan["namespace"]}}, headers=H)
    assert done.status_code == 201 and done.json()["new"] is True and len(done.json()["added"]) == 5 and done.json()["id"]
    text = (store.WORKSPACE.root / "ontology.ttl").read_text()
    g = Graph().parse(data=text, format="turtle")
    ns = "https://example.org/ontology#"
    assert (URIRef(ns + "OverdueFee"), RDF.type, OWL.Class) in g and (URIRef(ns + "OverdueFee"), RDFS.subClassOf, URIRef(ns + "Fee")) in g
    assert (URIRef(ns + "dueDate"), RDF.type, OWL.DatatypeProperty) in g                       # a property gets a small first letter
    assert (URIRef(ns + "ReadingRoom"), RDFS.subClassOf, None) not in g                        # not confirmed as "a kind of": no subclass
    assert (URIRef(ns + "Fee"), PROV, URIRef(t["Fee"])) in g and str(next(g.objects(URIRef(ns + "Fee"), SKOS.definition))).startswith("A sum of money")
    assert (URIRef(ns.rstrip("#")), RDF.type, OWL.Ontology) in g and ":OverdueFee a owl:Class" in text
    # run again: nothing is added twice; a new term goes into the same file, under the class that is there
    again = client.post("/api/vocab/ontology/plan", json={}, headers=H).json()
    assert all(r["there"] and r["there"]["file"] == "ontology.ttl" for r in again["terms"]) and again["files"][0]["name"] == "ontology.ttl"
    more = _add(client, Daily_overdue_fee="An overdue fee counted per day.")
    taxonomy.move([more["Daily overdue fee"]], t["Overdue fee"])
    r = client.post("/api/vocab/ontology", json={"items": [{"iri": more["Daily overdue fee"], "kind": "class"}, {"iri": t["Fee"], "kind": "class"}],
                                                  "pairs": [{"child": more["Daily overdue fee"], "parent": t["Overdue fee"]}], "target": {"file": again["files"][0]["id"]}}, headers=H).json()
    assert [a["label"] for a in r["added"]] == ["Daily overdue fee"] and r["skipped"][0]["label"] == "Fee" and r["new"] is False
    text = (store.WORKSPACE.root / "ontology.ttl").read_text()
    g = Graph().parse(data=text, format="turtle")
    assert (URIRef(ns + "DailyOverdueFee"), RDFS.subClassOf, URIRef(ns + "OverdueFee")) in g and "# Added from the vocabulary on" in text
    assert text.count(":Fee a owl:Class") == 1
    # the export now names the class made from each term, by the link and not by the name
    openpyxl = pytest.importorskip("openpyxl")
    rows = [list(r) for r in openpyxl.load_workbook(io.BytesIO(vocab_export.workbook()))["Terms"].iter_rows(values_only=True)]
    at = {c: rows[0].index(c) for c in ("Name", "Ontology kind", "Ontology term", "Linked by")}
    due = next(r for r in rows if r[at["Name"]] == "Due date")
    assert due[at["Ontology kind"]] == "data property" and due[at["Ontology term"]] == ns + "dueDate" and due[at["Linked by"]] == "made from this term"


def test_a_taken_name_a_bad_target_and_a_file_that_is_not_there_are_handled(client):
    t = _add(client, Loan="The lending of a volume.")
    (store.WORKSPACE.root / "model.ttl").write_text('@prefix : <http://example.org/m#> . @prefix owl: <http://www.w3.org/2002/07/owl#> .\n:Loan a owl:Class .\n')
    plan = promote.plan()
    assert plan["terms"][0]["there"] is None and plan["terms"][0]["sameName"]["file"] == "model.ttl"      # a class of the same name is pointed out, not taken for the term's
    fid = next(f["id"] for f in plan["files"] if f["name"] == "model.ttl")
    r = client.post("/api/vocab/ontology", json={"items": [{"iri": t["Loan"], "kind": "class"}], "pairs": [], "target": {"file": fid}}, headers=H).json()
    assert r["added"][0]["iri"] == "http://example.org/m#Loan2" and r["added"][0]["renamed"] is True      # the address is taken: the term gets its own
    text = (store.WORKSPACE.root / "model.ttl").read_text()
    assert "@prefix skos:" in text and "@prefix prov:" in text and Graph().parse(data=text, format="turtle")      # the prefixes it needs are added
    assert client.post("/api/vocab/ontology", json={"items": [{"iri": t["Loan"], "kind": "class"}], "target": {"new": "vocabulary.ttl"}}, headers=H).status_code == 422
    assert client.post("/api/vocab/ontology", json={"items": [{"iri": t["Loan"], "kind": "class"}], "target": {"new": "model.ttl"}}, headers=H).status_code == 409
    assert client.post("/api/vocab/ontology", json={"items": [{"iri": t["Loan"], "kind": "class"}], "target": {"new": "x.ttl", "namespace": "not an address"}}, headers=H).status_code == 422
    assert client.post("/api/vocab/ontology", json={"items": [{"iri": t["Loan"], "kind": "class"}], "target": {"file": "nope"}}, headers=H).status_code == 404


def test_a_property_says_what_it_belongs_to_and_what_it_leads_to(client):
    from rdflib.namespace import XSD
    t = _add(client, Loan="The lending of a volume.", Reader="A person who uses the library.", Due_date="The date on which a volume has to be back.",
             Number_of_renewals="The number of times a loan was extended.", Borrower="The reader who has a loan.", Central_library="The main house.", Library="A place that lends volumes.")
    plan = {r["label"]: r for r in promote.plan()["terms"]}
    assert plan["Due date"]["valueType"] == "date" and plan["Number of renewals"]["valueType"] == "whole number" and plan["Loan"]["valueType"] == "text"
    assert promote.plan()["types"][:3] == ["text", "number", "whole number"]
    r = client.post("/api/vocab/ontology", json={"target": {"new": "lib.ttl", "namespace": "http://example.org/lib#"}, "pairs": [], "items": [
        {"iri": t["Loan"], "kind": "class"}, {"iri": t["Reader"], "kind": "class"}, {"iri": t["Library"], "kind": "class"},
        {"iri": t["Due date"], "kind": "data", "of": t["Loan"], "valueType": "date"},
        {"iri": t["Number of renewals"], "kind": "data", "of": t["Loan"], "valueType": "whole number"},
        {"iri": t["Borrower"], "kind": "object", "of": t["Loan"], "to": t["Reader"]},
        {"iri": t["Central library"], "kind": "individual", "of": t["Library"]}]}, headers=H)
    assert r.status_code == 201 and len(r.json()["added"]) == 7
    g = Graph().parse(data=(store.WORKSPACE.root / "lib.ttl").read_text(), format="turtle")
    ns = "http://example.org/lib#"
    u = lambda x: URIRef(ns + x)      # noqa: E731
    assert (u("dueDate"), RDFS.domain, u("Loan")) in g and (u("dueDate"), RDFS.range, XSD.date) in g
    assert (u("numberOfRenewals"), RDFS.range, XSD.integer) in g
    assert (u("borrower"), RDF.type, OWL.ObjectProperty) in g and (u("borrower"), RDFS.domain, u("Loan")) in g and (u("borrower"), RDFS.range, u("Reader")) in g
    assert (u("CentralLibrary"), RDF.type, OWL.NamedIndividual) in g and (u("CentralLibrary"), RDF.type, u("Library")) in g
    # what a property points at must be a class: anything else is left unsaid
    more = _add(client, Shelf="A board for volumes.", Shelf_width="The length of a shelf.")
    client.post("/api/vocab/ontology", json={"target": {"file": r.json()["id"]}, "items": [{"iri": more["Shelf width"], "kind": "data", "of": t["Due date"], "valueType": "number"}]}, headers=H)
    g = Graph().parse(data=(store.WORKSPACE.root / "lib.ttl").read_text(), format="turtle")
    assert (u("shelfWidth"), RDFS.domain, None) not in g and (u("shelfWidth"), RDFS.range, XSD.decimal) in g


def test_a_name_alone_does_not_make_a_term_a_property_when_its_definition_says_otherwise():
    assert promote.guess({"label": "Application code", "definition": "Software logic that interprets the stored rows."}) == "class"
    assert promote.guess({"label": "Postal code", "definition": ""}) == "data"
    assert promote.guess({"label": "Due date", "definition": "The date on which a volume has to be back."}) == "data"
    assert promote.guess({"label": "Fee", "definition": "A sum of money a reader owes."}) == "class"
