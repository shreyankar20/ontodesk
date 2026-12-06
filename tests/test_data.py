"""Instance data outside the files: a source, a mapping, loading into the graph engine, and reading it back."""
import stat

import pytest
from fastapi.testclient import TestClient

from ontodesk.core import store
from ontodesk.data import config, mappings
from ontodesk.data.engine import BuiltinEngine
from ontodesk.main import app
from test_versions import H, upload

LIB = "https://example.org/library#"
MODEL = ("@prefix : <https://example.org/library#> .\n@prefix owl: <http://www.w3.org/2002/07/owl#> .\n@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n\n"
         ":Author a owl:Class .\n:Book a owl:Class .\n:title a owl:DatatypeProperty .\n:pages a owl:DatatypeProperty .\n:writtenBy a owl:ObjectProperty ; rdfs:domain :Book ; rdfs:range :Author .\n")
BOOKS = "isbn,title,pages,author_id\n111,The Long River,320,a1\n222,Stars Explained,,a2\n,No key here,10,a1\n111,The Long River (2nd printing),,a1\n"
AUTHORS = "id;name\na1;Ada Writer\na2;Sam \"Sky\" Reader\n"


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    store.UPLOAD_DIR = tmp_path / "uploads"
    store.configure(str(root), [], str(tmp_path / "state"))
    yield root
    BuiltinEngine._stores.clear()
    store.configure(None, [], str(tmp_path / "state"))


@pytest.fixture
def client():
    return TestClient(app)


def add_file(client, name, text):
    r = client.post("/api/data/sources/file", files={"file": (name, text.encode("utf-8"), "text/csv")}, data={"name": name}, headers=H)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def book_mapping(src):
    return {"source": src, "table": "books", "class": LIB + "Book", "key": "isbn", "label": "title",
            "columns": [{"column": "title", "property": LIB + "title"}, {"column": "pages", "property": LIB + "pages", "datatype": "http://www.w3.org/2001/XMLSchema#integer"},
                        {"column": "author_id", "property": LIB + "writtenBy", "kind": "link", "template": "https://example.org/library/Author/{key}"}]}


def test_a_file_is_mapped_loaded_and_read_back(ws, client):
    upload(client, "library.ttl", MODEL)
    books, authors = add_file(client, "books.csv", BOOKS), add_file(client, "authors.csv", AUTHORS)
    assert client.get(f"/api/data/sources/{books}/tables").json()["tables"] == [{"name": "books", "rows": None}]
    pre = client.get(f"/api/data/sources/{authors}/preview", params={"table": "authors"}).json()      # semicolons are recognised
    assert pre["columns"] == ["id", "name"] and pre["rows"][1] == ["a2", 'Sam "Sky" Reader']

    show = client.post("/api/data/mappings/preview", json={"mapping": book_mapping(books)}, headers=H).json()
    assert show["stats"] == {"rows": 4, "written": 2, "noKey": 1, "duplicates": 1, "missingColumns": [], "statements": 11}
    assert '<https://example.org/library/Book/111> <https://example.org/library#pages> "320"^^<http://www.w3.org/2001/XMLSchema#integer> .' in show["statements"]
    assert client.get("/api/data/summary").json()["counts"] == {}                                    # a preview loads nothing

    mb = client.post("/api/data/mappings", json={"mapping": book_mapping(books)}, headers=H).json()
    assert mb["template"] == "https://example.org/library/Book/{key}" and mb["name"] == "books → Book"
    ma = client.post("/api/data/mappings", json={"mapping": {"source": authors, "table": "authors", "class": LIB + "Author", "key": "id", "label": "name", "columns": []}}, headers=H).json()
    out = client.post("/api/data/refresh", headers=H).json()
    assert out["failed"] == [] and {m["name"]: m["written"] for m in out["loaded"]} == {"books → Book": 2, "authors → Author": 2} and out["model"] == {"files": 1}

    assert client.get("/api/data/summary").json()["counts"] == {LIB + "Book": 2, LIB + "Author": 2}
    got = client.get("/api/data/instances", params={"class": LIB + "Author", "q": "sky"}).json()
    assert got == {"total": 1, "items": [{"iri": "https://example.org/library/Author/a2", "label": 'Sam "Sky" Reader'}]}
    whole = client.get("/api/data/instance", params={"iri": "https://example.org/library/Book/111"}).json()
    assert [(o["source"], o["table"], o["key"]) for o in whole["origin"]] == [("books.csv", "books", "isbn")] and whole["origin"][0]["loaded"]
    one = whole["statements"]
    assert {"p": LIB + "writtenBy", "o": {"type": "uri", "value": "https://example.org/library/Author/a1"}} in one
    # model and data together: the book's author through the relation the ontology file declares
    q = "SELECT ?name WHERE { ?p a owl:ObjectProperty ; rdfs:range ?c . ?b ?p ?a . ?a a ?c ; rdfs:label ?name } ORDER BY ?name"
    res = client.post("/api/data/sparql", json={"query": q}).json()
    assert res["type"] == "select" and [r[0]["v"] for r in res["rows"]] == ["Ada Writer", 'Sam "Sky" Reader']
    one_book = client.post("/api/data/sparql", json={"query": "SELECT ?b ?n WHERE { ?b a :Book ; :pages ?n }"}).json()["rows"][0]
    assert one_book[0]["t"] == "uri" and one_book[1] == {"t": "lit", "v": "320", "lang": "", "dt": "xsd:integer"}
    assert client.post("/api/data/sparql", json={"query": "ASK { ?b a :Book }"}).json()["value"] is True
    assert client.post("/api/data/sparql", json={"query": "DROP ALL"}).status_code == 400
    assert LIB in (ws / "library.ttl").read_text() and "Long River" not in (ws / "library.ttl").read_text()   # the file holds no data

    # a refresh replaces the graph: a row that is gone from the source is gone from the engine
    src = config.source(books)
    open(src["path"], "w", encoding="utf-8").write("isbn,title,pages,author_id\n333,New Book,5,a2\n")
    last = client.post(f"/api/data/mappings/{mb['id']}/load", headers=H).json()["lastLoad"]
    assert last["ok"] and last["written"] == 1
    assert [i["label"] for i in client.get("/api/data/instances", params={"class": LIB + "Book"}).json()["items"]] == ["New Book"]

    # the data of a mapping can be removed while the mapping stays; "refresh all" then leaves it alone
    gone = client.post(f"/api/data/mappings/{ma['id']}/unload", headers=H).json()
    assert gone["paused"] is True and gone["lastLoad"]["removed"] is True and gone["key"] == "id"
    assert client.get("/api/data/summary").json()["counts"] == {LIB + "Book": 1}
    again = client.post("/api/data/refresh", headers=H).json()
    assert [m["name"] for m in again["skipped"]] == ["authors → Author"] and [m["name"] for m in again["loaded"]] == ["books → Book"]
    assert client.post(f"/api/data/mappings/{ma['id']}/load", headers=H).json()["lastLoad"]["written"] == 2      # loading it by itself brings it back
    assert client.post("/api/data/refresh", headers=H).json()["skipped"] == []

    assert client.delete(f"/api/data/sources/{books}", headers=H).status_code == 409                # still used by a mapping
    assert client.delete(f"/api/data/mappings/{mb['id']}", headers=H).status_code == 204
    assert client.get("/api/data/summary").json()["counts"] == {LIB + "Author": 2}                   # its instances went with it
    assert client.delete(f"/api/data/sources/{books}", headers=H).status_code == 204 and ma["id"] in mappings.all_mappings()


def test_secrets_stay_out_of_the_page_and_out_of_the_workspace(ws, client, tmp_path):
    made = client.post("/api/data/sources", json={"settings": {"type": "postgres", "name": "Warehouse", "host": "db.example.org", "user": "reader", "password": "s3cret"}}, headers=H)
    assert made.status_code == 201 and "password" not in made.json() and made.json()["has_password"] is True
    sid = made.json()["id"]
    assert "s3cret" not in client.get("/api/data/sources").text
    client.put(f"/api/data/sources/{sid}", json={"settings": {"name": "Warehouse 2", "host": "db.example.org", "user": "reader", "password": ""}}, headers=H)
    assert config.source(sid)["password"] == "s3cret" and config.source(sid)["name"] == "Warehouse 2"   # an empty field keeps the stored one
    path = tmp_path / "state" / "connections.json"
    assert "s3cret" in path.read_text() and stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not any("s3cret" in p.read_text(errors="ignore") for p in ws.rglob("*") if p.is_file())
    assert client.put("/api/data/engine", json={"settings": {"kind": "fuseki", "url": "http://127.0.0.1:9", "dataset": "x", "user": "admin", "password": "pw"}}, headers=H).status_code == 200
    assert "pw" not in client.get("/api/data/engine").text.replace("password", "")
    r = client.post("/api/data/engine/test", json={"settings": {"kind": "fuseki", "url": "http://127.0.0.1:9", "dataset": "x"}}, headers=H)
    assert r.status_code == 502 and "could not be reached" in r.json()["detail"]
    assert client.get("/api/data/summary").json()["counts"] == {}                                    # an engine that is down does not break the page
    assert client.post("/api/data/sources", json={"settings": {"type": "postgres", "name": "x"}}).status_code == 403


def test_what_a_mapping_must_have(ws, client):
    src = add_file(client, "books.csv", BOOKS)
    bad = lambda **kw: client.post("/api/data/mappings", json={"mapping": {**book_mapping(src), **kw}}, headers=H)  # noqa: E731
    assert bad(key="").status_code == 422 and bad(**{"class": ""}).status_code == 422 and bad(template="https://example.org/Book/").status_code == 422
    assert bad(columns=[{"column": "author_id", "property": LIB + "writtenBy", "kind": "link"}]).status_code == 422   # a link needs to know where its targets live
    r = client.post("/api/data/mappings/preview", json={"mapping": {**book_mapping(src), "key": "nope"}}, headers=H)
    assert r.status_code == 400 and "isbn" in r.json()["detail"]
    assert client.post("/api/data/sources/file", files={"file": ("notes.pdf", b"x", "application/pdf")}, headers=H).status_code == 415


def test_an_excel_file_has_one_table_per_sheet(ws, client, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    wb.active.title = "Vendors"
    for row in (["id", "name", "since"], ["V1", "Acme Paper", "2019-04-01"], [None, None, None], ["V2", "Blue Ink", None]):
        wb.active.append(row)
    wb.create_sheet("Empty")
    path = tmp_path / "master.xlsx"
    wb.save(path)
    r = client.post("/api/data/sources/file", files={"file": ("master.xlsx", path.read_bytes(), "application/octet-stream")}, headers=H)
    sid = r.json()["id"]
    assert [t["name"] for t in client.get(f"/api/data/sources/{sid}/tables").json()["tables"]] == ["Vendors", "Empty"]
    pre = client.get(f"/api/data/sources/{sid}/preview", params={"table": "Vendors"}).json()
    assert pre["columns"] == ["id", "name", "since"] and pre["rows"] == [["V1", "Acme Paper", "2019-04-01"], ["V2", "Blue Ink", None]]   # the empty row is skipped
    m = client.post("/api/data/mappings", json={"mapping": {"source": sid, "table": "Vendors", "class": LIB + "Author", "key": "id", "label": "name", "columns": []}}, headers=H).json()
    assert client.post(f"/api/data/mappings/{m['id']}/load", headers=H).json()["lastLoad"]["written"] == 2


def test_the_loaded_data_becomes_a_file_that_imports_the_model(ws, client, tmp_path):
    import pyoxigraph as ox
    model = MODEL.replace(":Author a owl:Class .", "<https://example.org/library> a owl:Ontology .\n:Author a owl:Class .")
    fid = upload(client, "library.ttl", model).json()["id"]
    books, authors = add_file(client, "books.csv", BOOKS), add_file(client, "authors.csv", AUTHORS)
    client.post("/api/data/mappings", json={"mapping": book_mapping(books)}, headers=H)
    client.post("/api/data/mappings", json={"mapping": {"source": authors, "table": "authors", "class": LIB + "Author", "key": "id", "label": "name", "columns": []}}, headers=H)
    assert client.get("/api/data/export").json()["files"] == []                                       # nothing is loaded yet
    client.post("/api/data/refresh", headers=H)
    plan = client.get("/api/data/export").json()["files"]
    assert [(f["name"], f["model"], f["instances"], f["ontology"], f["folder"]) for f in plan] == [("library-data.ttl", "library.ttl", 4, "https://example.org/library", None)]

    r = client.get("/api/data/export/download", params={"file": fid})
    assert r.status_code == 200 and 'filename="library-data.ttl"' in r.headers["content-disposition"]
    text = r.text
    assert text.startswith("# Generated by OntoDesk") and "owl:imports <https://example.org/library>" in text
    assert "book:111 rdf:type :Book ;" in text and ":writtenBy author:a1" in text and ':pages "320"^^xsd:integer' in text
    triples = list(ox.parse(text.encode(), format=ox.RdfFormat.TURTLE))                                # it is valid Turtle
    typed = {t.subject.value for t in triples if t.predicate.value.endswith("#type") and t.object.value in (LIB + "Book", LIB + "Author")}
    assert typed == {"https://example.org/library/Book/111", "https://example.org/library/Book/222", "https://example.org/library/Author/a1", "https://example.org/library/Author/a2"}
    assert any(t.object.value == 'Sam "Sky" Reader' for t in triples)
    assert "Long River" not in (ws / "library.ttl").read_text()                                        # the model file is not touched
    # without knowing where the actual model file is, there is no place to write to: only the download
    assert client.post("/api/data/export", json={"file": fid}, headers=H).status_code == 400

    # with the actual file known, the data file is written next to it, and never over a file that is not ours
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "library.ttl").write_text(model)
    from ontodesk.versions.sync import set_origin
    set_origin(fid, repo / "library.ttl")
    done = client.post("/api/data/export", json={"file": fid}, headers=H)
    assert done.status_code == 200 and done.json()["instances"] == 4 and (repo / "library-data.ttl").read_text().startswith("# Generated by OntoDesk")
    assert client.post("/api/data/export", json={"file": fid}, headers=H).status_code == 200            # our own file is replaced
    (repo / "library-data.ttl").write_text("# someone's own notes\n")
    assert client.post("/api/data/export", json={"file": fid}, headers=H).status_code == 409


    # into a folder the user chose: the data file and the mappings; an existing file is only replaced when asked
    from ontodesk.core import store
    out = tmp_path / "out"
    out.mkdir()
    body = {"folder": str(out), "what": "data", "file": fid}
    assert client.post("/api/data/export/save", json=body, headers=H).status_code == 403               # no access to local files
    store.LOCAL_FILES = True
    try:
        done = client.post("/api/data/export/save", json=body, headers=H)
        assert done.status_code == 200 and done.json()["path"] == str(out / "library-data.ttl") and "owl:imports" in (out / "library-data.ttl").read_text()
        again = client.post("/api/data/export/save", json=body, headers=H)
        assert again.status_code == 409 and again.json()["code"] == "exists"
        assert client.post("/api/data/export/save", json={**body, "replace": True}, headers=H).status_code == 200
        assert client.post("/api/data/export/save", json={"folder": str(out), "what": "r2rml"}, headers=H).status_code == 200
        assert "rr:TriplesMap" in (out / "mappings.r2rml.ttl").read_text() or "TriplesMap" in (out / "mappings.r2rml.ttl").read_text()
        assert client.post("/api/data/export/save", json={**body, "folder": str(out / "nope")}, headers=H).status_code == 404
        assert client.post("/api/data/export/save", json={**body, "folder": ""}, headers=H).status_code == 400
    finally:
        store.LOCAL_FILES = False


def test_one_class_from_several_tables_and_the_count_of_different_values(ws, client):
    """A list of values is spread over the tables that use it: each table names its own column, the same value is one instance."""
    upload(client, "library.ttl", MODEL)
    loans = add_file(client, "loans.csv", "loan,branch,branch_name\n1,N1,North\n2,N1,North\n3,S1,South\n4,,\n")
    prof = client.post(f"/api/data/sources/{loans}/profile", json={"table": "loans", "columns": ["loan", "branch"]}, headers=H).json()
    assert prof == {"rows": 4, "approx": False, "counts": {"loan": 4, "branch": 2}, "sample": None}
    both = {"source": loans, "class": LIB + "Author", "inputs": [
        {"table": "loans", "key": "branch", "label": "branch_name", "columns": [{"column": "branch", "property": LIB + "title"}]},
        {"table": "loans", "key": "loan", "columns": []}]}
    show = client.post("/api/data/mappings/preview", json={"mapping": both}, headers=H).json()
    assert show["tables"] == [{"table": "loans", "rows": 3, "new": 2}, {"table": "loans", "rows": 4, "new": 4}]   # only the columns in use, each value once
    assert show["stats"]["written"] == 6 and show["stats"]["noKey"] == 1
    made = client.post("/api/data/mappings", json={"mapping": both}, headers=H).json()
    assert made["name"] == "loans +1 → Author" and len(made["inputs"]) == 2 and made["key"] == "branch"
    done = client.post(f"/api/data/mappings/{made['id']}/load", headers=H).json()["lastLoad"]
    assert done["written"] == 6 and [t["new"] for t in done["tables"]] == [2, 4]
    one = client.get("/api/data/instance", params={"iri": "https://example.org/library/Author/N1"}).json()
    assert {"p": LIB + "title", "o": {"type": "literal", "value": "N1"}} in one["statements"]      # the key column can also be a property


def test_all_quality_issues_download_as_one_csv(ws, client):
    import csv
    import io
    fid = upload(client, "library.ttl", MODEL).json()["id"]
    shown = client.get("/api/quality", params={"files": fid}).json()
    assert all("_all" not in c for c in shown["checks"])
    r = client.get("/api/quality/download", params={"files": fid})
    assert r.status_code == 200 and 'filename="library-quality.csv"' in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert rows[0] == ["Severity", "Check", "Term", "Address", "Message", "Related terms", "File"]
    assert len(rows) - 1 == sum(c["count"] for c in shown["checks"])
    assert any(row[2] == ":Book" and row[3] == LIB + "Book" and row[6] == "library.ttl" for row in rows[1:])


class _FakeCursor:
    """Stands in for a database: records what it is asked and answers from a script."""

    def __init__(self, log, answers):
        self.log, self.answers, self.description, self._rows = log, answers, [], []

    def execute(self, sql, *args, **kwargs):
        self.log.append(sql)
        for needle, (cols, rows) in self.answers.items():
            if needle in sql:
                self.description, self._rows = [(c,) for c in cols], rows
                return
        raise RuntimeError("no such table")

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0]


def test_databricks_is_asked_in_its_own_words(monkeypatch):
    from ontodesk.data import sources
    log, seen = [], {}
    answers = {"current_user()": (["u", "c", "s"], [("me@example.org", "main", "shop")]),
               "SHOW TABLES IN `main`.`shop`": (["database", "tableName", "isTemporary"], [("shop", "orders", False), ("shop", "tmp", True)]),
               "approx_count_distinct": (["n", "a"], [(500, 4)]),
               "SELECT DISTINCT `order type`": (["order type"], [("WEB",), ("POS",)])}

    class Conn:
        def cursor(self):
            return _FakeCursor(log, answers)

        def close(self):
            pass

    class Module:
        @staticmethod
        def connect(**kw):
            seen.update(kw)
            return Conn()

    monkeypatch.setattr(sources, "_need", lambda module, what: Module)
    src = {"type": "databricks", "host": "https://adb-1.example.net/", "http_path": "/sql/1.0/warehouses/x", "password": "token", "catalog": "main", "schema": "shop"}
    assert sources.test(src)["detail"] == "Signed in as me@example.org (main.shop). 1 table and views can be read."
    assert seen["server_hostname"] == "adb-1.example.net" and seen["access_token"] == "token" and seen["catalog"] == "main"
    assert sources.tables(src) == [{"name": "shop.orders", "rows": None}]                         # temporary views are left out
    assert sources.read(src, "shop.orders", None, 5, ["order type"]) == (["order type"], [("WEB",), ("POS",)])
    assert log[-1] == "SELECT DISTINCT `order type` FROM `shop`.`orders` LIMIT 5"
    assert sources.profile(src, "shop.orders", None, ["order type"], 100) == {"rows": 500, "approx": True, "counts": {"order type": 4}, "sample": 100}
    assert log[-1] == "SELECT COUNT(*), approx_count_distinct(`order type`) FROM (SELECT `order type` FROM `shop`.`orders` LIMIT 100) AS q"
    with pytest.raises(sources.SourceError, match="Databricks could not run that: no such table"):
        sources.read(src, "shop.gone", None, 5)
    with pytest.raises(sources.SourceError, match="server hostname"):
        sources.test({"type": "databricks"})


def test_mappings_go_out_as_r2rml_and_come_back(ws, client):
    upload(client, "library.ttl", MODEL)
    books = add_file(client, "books.csv", BOOKS)
    client.post("/api/data/mappings", json={"mapping": book_mapping(books)}, headers=H)
    two = {"source": books, "class": LIB + "Author", "inputs": [{"table": "books", "key": "author_id", "columns": []}, {"query": "SELECT a FROM t", "key": "a", "columns": []}]}
    client.post("/api/data/mappings", json={"mapping": two}, headers=H)
    r = client.get("/api/data/mappings/r2rml")
    text = r.text
    assert r.status_code == 200 and "mappings.r2rml.ttl" in r.headers["content-disposition"]
    assert 'rr:logicalTable [ rr:tableName "\\"books\\"" ]' in text and 'rr:sqlQuery "SELECT a FROM t"' in text
    assert 'rr:subjectMap [ rr:template "https://example.org/library/Book/{\\"isbn\\"}" ; rr:class <https://example.org/library#Book> ]' in text
    assert 'rr:objectMap [ rr:column "\\"pages\\"" ; rr:datatype <http://www.w3.org/2001/XMLSchema#integer> ]' in text
    assert 'rr:objectMap [ rr:template "https://example.org/library/Author/{\\"author_id\\"}" ; rr:termType rr:IRI ]' in text

    before = {m["id"]: m for m in client.get("/api/data/mappings").json()["mappings"]}
    for mid in before:
        client.delete(f"/api/data/mappings/{mid}", headers=H)
    back = client.post("/api/data/mappings/r2rml", files={"file": ("m.ttl", text.encode(), "text/turtle")}, data={"source": books}, headers=H)
    assert back.status_code == 201 and sorted(back.json()["created"]) == sorted(m["name"] for m in before.values()) and back.json()["notes"] == []
    after = client.get("/api/data/mappings").json()["mappings"]
    strip = lambda m: {k: m[k] for k in ("name", "class", "template", "inputs")}      # noqa: E731
    assert sorted(map(strip, after), key=lambda m: m["name"]) == sorted(map(strip, before.values()), key=lambda m: m["name"])

    # a file from another tool: what does not fit is said, the rest is taken
    other = """@prefix rr: <http://www.w3.org/ns/r2rml#> . @prefix ex: <https://example.org/library#> .
<#A> rr:logicalTable [ rr:tableName "SHOP.AUTHORS" ] ; rr:subjectMap [ rr:template "https://example.org/a/{ID}" ; rr:class ex:Author ] ;
  rr:predicateObjectMap [ rr:predicate ex:title ; rr:objectMap [ rr:column "NAME" ; rr:language "en" ] ] ;
  rr:predicateObjectMap [ rr:predicate ex:writtenBy ; rr:objectMap [ rr:parentTriplesMap <#B> ] ] .
<#B> rr:logicalTable [ rr:tableName "T" ] ; rr:subjectMap [ rr:template "https://example.org/b/{X}-{Y}" ; rr:class ex:Book ] ."""
    got = client.post("/api/data/mappings/r2rml", files={"file": ("o.ttl", other.encode(), "text/turtle")}, data={"source": books}, headers=H).json()
    assert len(got["created"]) == 1 and any("joins another table" in n for n in got["notes"]) and any("not made from one column" in n for n in got["notes"])
    made = [m for m in client.get("/api/data/mappings").json()["mappings"] if m["template"] == "https://example.org/a/{key}"][0]
    assert made["inputs"] == [{"table": "SHOP.AUTHORS", "query": "", "key": "ID", "keys": ["ID"], "label": "", "columns": [{"column": "NAME", "property": LIB + "title", "kind": "value", "datatype": "", "lang": "en"}]}]
    assert client.post("/api/data/mappings/r2rml", files={"file": ("x.ttl", b"@prefix : <urn:x:> . :a :b :c .", "text/turtle")}, data={"source": books}, headers=H).status_code == 422


def test_an_opened_r2rml_file_is_recognised_and_imported(ws, client):
    model = upload(client, "library.ttl", MODEL).json()["id"]
    books = add_file(client, "books.csv", BOOKS)
    client.post("/api/data/mappings", json={"mapping": book_mapping(books)}, headers=H)
    text = client.get("/api/data/mappings/r2rml").text
    opened = upload(client, "books-map.ttl", text).json()["id"]
    assert client.get("/api/data/mappings/r2rml/check", params={"file": model}).json()["mappings"] == 0      # an ordinary ontology file
    assert client.get("/api/data/mappings/r2rml/check", params={"file": opened}).json() == {"file": opened, "name": "books-map.ttl", "mappings": 1, "notes": []}
    r = client.post("/api/data/mappings/r2rml/file", json={"file": opened, "source": books}, headers=H)
    assert r.status_code == 201 and r.json()["created"] == ["books → Book"] and len(client.get("/api/data/mappings").json()["mappings"]) == 2


SHAPES = ("@prefix : <https://example.org/library#> .\n@prefix sh: <http://www.w3.org/ns/shacl#> .\n@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\n\n"
          ":BookShape a sh:NodeShape ; sh:targetClass :Book ; sh:property [ sh:path :pages ; sh:minCount 1 ; sh:datatype xsd:integer ; sh:message \"A book needs its number of pages.\" ] .\n")


def test_loaded_instances_are_checked_against_the_shapes(ws, client):
    model, shapes = upload(client, "library.ttl", MODEL).json()["id"], upload(client, "shapes.ttl", SHAPES).json()["id"]
    assert client.get("/api/data/shacl", params={"files": f"{model},{shapes}"}).json()["instances"] == 0      # nothing loaded yet
    books = add_file(client, "books.csv", BOOKS)
    made = client.post("/api/data/mappings", json={"mapping": book_mapping(books)}, headers=H).json()
    client.post(f"/api/data/mappings/{made['id']}/load", headers=H)
    got = client.get("/api/data/shacl", params={"files": f"{model},{shapes}"}).json()
    assert (got["shapes"], got["instances"], got["count"], got["by"]) == (1, 2, 1, "the app")                # book 222 has no pages
    assert got["items"] == [{"iri": "https://example.org/library/Book/222", "message": ":pages: A book needs its number of pages.", "severity": "error"}]
    assert client.get("/api/data/shacl", params={"files": model}).json()["shapes"] == 0                         # without the shapes file there is nothing to check against
    rows = client.get("/api/quality/download", params={"files": f"{model},{shapes}"}).text.splitlines()
    assert rows[-1] == 'error,SHACL on loaded data,222,https://example.org/library/Book/222,:pages: A book needs its number of pages.,,loaded data'


def test_the_reasoner_says_when_it_is_not_installed_and_reads_explanations(ws, client, monkeypatch):
    from ontodesk.core import reasoner
    monkeypatch.setattr(reasoner, "find", lambda: None)
    fid = upload(client, "library.ttl", MODEL).json()["id"]
    assert client.get("/api/reason").json()["available"] is False
    r = client.post("/api/reason", json={"files": [fid], "reasoner": "elk"})
    assert r.status_code == 501 and "not part of this installation" in r.json()["detail"]
    why = "## [Odd](urn:z#Odd) SubClassOf [Nothing](http://www.w3.org/2002/07/owl#Nothing) ##\n\n  - [Odd](urn:z#Odd) SubClassOf [Plant](urn:z#Plant)\n  - [Animal](urn:z#Animal) DisjointWith [Plant](urn:z#Plant)\n\n# Axiom Impact \n- [Odd](urn:z#Odd) SubClassOf [Plant](urn:z#Plant) [zoo]\n"
    assert reasoner._explanations(why) == [{"iri": "urn:z#Odd", "because": ["Odd SubClassOf Plant", "Animal DisjointWith Plant"]}]


def test_one_table_with_the_values_of_a_list_in_several_columns(ws, client):
    upload(client, "library.ttl", MODEL)
    src = add_file(client, "trips.csv", "trip,from_city,to_city,carrier\n1,Oslo,Rome,Sky\n2,Rome,Lima,Sky\n3,Oslo,,Sea\n")
    m = {"source": src, "class": LIB + "Author", "inputs": [{"table": "trips", "keys": ["from_city", "to_city", "from_city"], "label": "from_city", "columns": []}]}
    made = client.post("/api/data/mappings", json={"mapping": m}, headers=H).json()
    assert made["inputs"][0]["keys"] == ["from_city", "to_city"] and made["key"] == "from_city"          # each key column once; the first is the main one
    show = client.post("/api/data/mappings/preview", json={"mapping": m}, headers=H).json()
    assert show["tables"] == [{"table": "trips", "rows": 2, "new": 2}, {"table": "trips (to_city)", "rows": 3, "new": 1}] and show["stats"]["noKey"] == 1
    done = client.post(f"/api/data/mappings/{made['id']}/load", headers=H).json()["lastLoad"]
    assert done["written"] == 3                                                                         # Oslo, Rome, Lima: each city once, from either column
    names = sorted(i["iri"].rsplit("/", 1)[-1] for i in client.get("/api/data/instances", params={"class": LIB + "Author"}).json()["items"])
    assert names == ["Lima", "Oslo", "Rome"]
    text = client.get("/api/data/mappings/r2rml").text
    assert text.count("rr:TriplesMap") == 2 and '{\\"to_city\\"}' in text                               # written out as one map per key column


def test_a_scan_suggests_the_lists_of_values_and_makes_mappings_from_the_ticked_ones(ws, client, tmp_path):
    """Few repeated values are a code list, the same values in several tables are one list, a value per row is an
    identifier; amounts, dates and free text are left out. Ticked suggestions become mappings; nothing is loaded."""
    openpyxl = pytest.importorskip("openpyxl")
    import random
    from ontodesk.data import suggest
    rnd = random.Random(7)
    cur, country = ["EUR", "USD", "GBP", "JPY", "CHF", "SEK"], ["DE", "FR", "US", "GB", "JP", "CH", "SE"]
    wb = openpyxl.Workbook()
    inv = wb.active
    inv.title = "invoices"
    inv.append(["invoice_no", "currency", "amount", "country", "paid", "note"])
    for i in range(300):
        inv.append([f"INV{i:05d}", rnd.choice(cur), round(rnd.uniform(1, 9000), 2), rnd.choice(country), rnd.choice(["X", ""]), f"free text about invoice {i} " + "x" * rnd.randint(40, 70)])
    pay = wb.create_sheet("payments")
    pay.append(["payment_no", "curr", "land"])
    for i in range(200):
        pay.append([f"P{i:05d}", rnd.choice(cur[:5]), rnd.choice(country)])
    path = tmp_path / "books.xlsx"
    wb.save(path)
    sid = client.post("/api/data/sources/file", files={"file": ("books.xlsx", path.read_bytes(), "application/octet-stream")}, headers=H).json()["id"]

    assert client.get("/api/data/suggest").json()["status"] == "none"
    r = client.post("/api/data/suggest", json={"source": sid, "sql": ["SELECT * FROM invoices i JOIN payments p ON p.curr = i.currency WHERE i.country = 'DE' -- land"]}, headers=H)
    assert r.status_code == 202 and r.json()["total"] == 2
    suggest.wait()
    got = client.get("/api/data/suggest").json()
    assert got["status"] == "done" and got["done"] == 2 and got["skipped"] == []
    by = {tuple(sorted((m["table"], m["column"]) for m in g["members"])): g for g in got["groups"]}
    money = by[(("invoices", "currency"), ("payments", "curr"))]                                       # other names, same values: one list
    assert (money["kind"], money["values"], money["tables"], money["usedInFilters"]) == ("shared", 6, 2, True) and "EUR" in money["sample"]
    lands = by[(("invoices", "country"), ("payments", "land"))]
    assert lands["kind"] == "shared" and lands["values"] == 7 and lands["usedInFilters"]               # `land` only stands in a comment
    assert {g["kind"] for k, g in by.items() if k in ((("invoices", "invoice_no"),), (("payments", "payment_no"),))} == {"identifier"}
    seen = {c for k in by for _, c in k}
    assert "amount" not in seen and "note" not in seen                                                 # an amount and free text are not master data
    assert [g["kind"] for g in got["groups"]][-2:] == ["identifier", "identifier"] and got["groups"][0]["kind"] == "shared"
    text = client.get("/api/data/suggest/download").text
    assert "currency" in text and "Shared across tables" in text

    assert client.post("/api/data/suggest/create", json={"items": []}, headers=H).status_code == 422
    made = client.post("/api/data/suggest/create", json={"items": [{"class": LIB + "Currency", "members": money["members"]}]}, headers=H)
    assert made.status_code == 201
    m = next(x for x in client.get("/api/data/mappings").json()["mappings"] if x["class"] == LIB + "Currency")
    assert [(i["table"], i["keys"]) for i in m["inputs"]] == [("invoices", ["currency"]), ("payments", ["curr"])] and not m.get("lastLoad")
    assert client.post(f"/api/data/mappings/{m['id']}/load", headers=H).json()["lastLoad"]["written"] == 6   # the list, each value once


def test_mappings_made_for_a_source_this_computer_lacks_can_be_pointed_at_one_it_has(ws, client):
    """Mappings live in the workspace folder, connections on one computer: on another computer the source is missing."""
    import json
    sid = add_file(client, "items.csv", "code;name\nA;Alder\nB;Birch\n")
    made = client.post("/api/data/mappings", json={"mapping": {"source": sid, "class": "https://example.org/Item", "table": "items", "key": "code"}}, headers=H).json()
    assert made["sourceName"] == "items.csv" and made["sourceType"] == "file"                  # the name of its source is kept with the mapping
    assert client.get("/api/data/mappings").json()["missing"] == []
    # the same workspace folder on another computer: the mapping is there, the connection is not
    path = ws / ".ontodesk" / "mappings.json"
    data = json.loads(path.read_text())
    data[made["id"]]["source"] = "gone000000"
    path.write_text(json.dumps(data))
    got = client.get("/api/data/mappings").json()
    assert got["missing"] == [{"id": "gone000000", "name": "items.csv", "type": "file", "count": 1}]
    assert got["mappings"][0]["sourceMissing"] is True and got["mappings"][0]["sourceName"] == "items.csv"
    assert client.post("/api/data/mappings/source", json={"old": "gone000000", "new": "nope"}, headers=H).status_code == 404
    assert client.post("/api/data/mappings/source", json={"old": "gone000000", "new": sid}, headers=H).json() == {"changed": 1}
    got = client.get("/api/data/mappings").json()
    assert got["missing"] == [] and got["mappings"][0]["sourceMissing"] is False and got["mappings"][0]["source"] == sid
