"""Data sources the instance data is read from: a CSV or Excel file, PostgreSQL, Snowflake, Oracle, Databricks.
Always read-only.

Every source answers the same three questions: is it reachable, which tables does it have, and what are the rows
of one table (or of a query). The database drivers are optional parts of the app and are only loaded when used."""

from __future__ import annotations

import csv
from pathlib import Path
import re

from ontodesk.core import store
from ontodesk.core.store import ApiError

TYPES = ("file", "postgres", "snowflake", "oracle", "databricks")
PREVIEW_ROWS = 50


class SourceError(ApiError):
    def __init__(self, detail: str, status: int = 400):
        super().__init__(status, "source", detail)


def _need(module: str, what: str):
    try:
        return __import__(module, fromlist=["x"])
    except ImportError as err:
        raise SourceError(f"{what} needs a part of the app that is not installed here ({module}). See docs/RUN.md.", 501) from err


def files_dir() -> Path:
    """Where files uploaded as a data source are kept (the app's private folder, not the workspace)."""
    return store.DRAFTS.dir.parent / "data-files"


# ---------------------------------------------------------------- a CSV or Excel file

def _file_path(src: dict) -> Path:
    p = Path(src.get("path") or "")
    if not p.is_file():
        raise SourceError(f"The file {p.name or '(none)'} is not there (any more).", 404)
    return p


def _file_tables(src: dict) -> list[dict]:
    p = _file_path(src)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        wb = _need("openpyxl", "Reading Excel files").load_workbook(p, read_only=True, data_only=True)
        try:
            return [{"name": ws.title, "rows": max((ws.max_row or 1) - 1, 0)} for ws in wb.worksheets]
        finally:
            wb.close()
    return [{"name": p.stem, "rows": None}]


def _file_read(src: dict, table: str | None, limit: int | None):
    p = _file_path(src)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        wb = _need("openpyxl", "Reading Excel files").load_workbook(p, read_only=True, data_only=True)
        try:
            ws = wb[table] if table and table in wb.sheetnames else wb.worksheets[0]
            it = ws.iter_rows(values_only=True)
            head = next(it, None)
            if head is None:
                return [], []
            cols = [str(c).strip() if c is not None else f"column{i + 1}" for i, c in enumerate(head)]
            rows = []
            for r in it:
                if all(v is None or v == "" for v in r):
                    continue
                rows.append(tuple(r[:len(cols)]) + (None,) * (len(cols) - len(r)))
                if limit and len(rows) >= limit:
                    break
            return cols, rows
        finally:
            wb.close()
    raw = p.read_bytes()
    text = raw.decode("utf-8-sig", "replace")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    it = csv.reader(text.splitlines(), dialect)
    head = next(it, None)
    if head is None:
        return [], []
    cols = [c.strip() or f"column{i + 1}" for i, c in enumerate(head)]
    rows = []
    for r in it:
        if not any(v.strip() for v in r):
            continue
        rows.append(tuple((v if v != "" else None) for v in (r + [""] * len(cols))[:len(cols)]))
        if limit and len(rows) >= limit:
            break
    return cols, rows


# ---------------------------------------------------------------- PostgreSQL

def _pg(src: dict):
    psycopg = _need("psycopg", "Connecting to PostgreSQL")
    try:
        return psycopg.connect(host=src.get("host") or "localhost", port=int(src.get("port") or 5432), dbname=src.get("database") or "postgres",
                               user=src.get("user") or None, password=src.get("password") or None, connect_timeout=10,
                               options="-c default_transaction_read_only=on -c statement_timeout=120000", autocommit=True)
    except Exception as err:                         # the driver's own message says what is wrong (host, password, database)
        raise SourceError(f"Could not connect to PostgreSQL: {str(err).strip().splitlines()[0]}", 502) from err


def _pg_tables(src: dict) -> list[dict]:
    with _pg(src) as conn:
        rows = conn.execute(
            "SELECT t.table_schema, t.table_name, c.reltuples::bigint FROM information_schema.tables t "
            "LEFT JOIN pg_class c ON c.relname = t.table_name AND c.relnamespace = (SELECT oid FROM pg_namespace WHERE nspname = t.table_schema) "
            "WHERE t.table_schema NOT IN ('pg_catalog', 'information_schema') ORDER BY 1, 2").fetchall()
    return [{"name": f"{s}.{t}", "rows": n if n is not None and n >= 0 else None} for s, t, n in rows]


def _pg_from(psycopg, table: str | None, query: str | None):
    if query:
        return psycopg.sql.SQL("({}) AS q").format(psycopg.sql.SQL(_one_statement(query)))
    return psycopg.sql.Identifier(*table.split(".", 1))


def _pg_read(src: dict, table: str | None, query: str | None, limit: int | None, columns: list[str] | None = None):
    psycopg = _need("psycopg", "Connecting to PostgreSQL")
    with _pg(src) as conn:
        what = psycopg.sql.SQL("DISTINCT ") + psycopg.sql.SQL(", ").join(psycopg.sql.Identifier(c) for c in columns) if columns else psycopg.sql.SQL("*")
        sql = psycopg.sql.SQL("SELECT {} FROM {}").format(what, _pg_from(psycopg, table, query))
        if limit:
            sql += psycopg.sql.SQL(" LIMIT {}").format(psycopg.sql.Literal(int(limit)))
        try:
            cur = conn.execute(sql)
            return [d.name for d in cur.description], cur.fetchall()
        except Exception as err:
            raise SourceError(f"PostgreSQL could not run that: {str(err).strip().splitlines()[0]}") from err


def _pg_profile(src: dict, table: str | None, query: str | None, columns: list[str], sample: int | None = None) -> dict:
    psycopg = _need("psycopg", "Connecting to PostgreSQL")
    with _pg(src) as conn:
        sql = psycopg.sql
        counts = sql.SQL(", ").join(sql.SQL("COUNT(DISTINCT {})").format(sql.Identifier(c)) for c in columns)
        source = _pg_from(psycopg, table, query)
        if sample:                                   # only the first rows: quick on any table, and enough to tell a short list from an identifier
            source = sql.SQL("(SELECT {} FROM {} LIMIT {}) AS s").format(sql.SQL(", ").join(sql.Identifier(c) for c in columns), source, sql.Literal(int(sample)))
        try:
            row = conn.execute(sql.SQL("SELECT COUNT(*), {} FROM {}").format(counts, source)).fetchone()
        except Exception as err:
            raise SourceError(f"PostgreSQL could not run that: {str(err).strip().splitlines()[0]}") from err
    return {"rows": row[0], "approx": False, "counts": dict(zip(columns, row[1:]))}


# ---------------------------------------------------------------- Snowflake

def _sf(src: dict):
    sf = _need("snowflake.connector", "Connecting to Snowflake")
    args = {k: src[k] for k in ("account", "user", "role", "warehouse", "database", "schema") if src.get(k)}
    if src.get("private_key"):                       # a key pair: the private key as text, with its passphrase if it has one
        ser = _need("cryptography.hazmat.primitives.serialization", "Signing in to Snowflake with a key")
        try:
            key = ser.load_pem_private_key(src["private_key"].encode(), password=(src.get("passphrase") or "").encode() or None)
        except Exception as err:
            raise SourceError("The private key could not be read. Check the key text and its passphrase.") from err
        args["private_key"] = key.private_bytes(ser.Encoding.DER, ser.PrivateFormat.PKCS8, ser.NoEncryption())
    elif src.get("password"):
        args["password"] = src["password"]
    try:
        return sf.connect(login_timeout=20, network_timeout=120, client_session_keep_alive=False, **args)
    except Exception as err:
        raise SourceError(f"Could not connect to Snowflake: {str(err).strip().splitlines()[0]}", 502) from err


def _sf_name(name: str) -> str:
    return ".".join('"' + part.replace('"', '""') + '"' for part in name.split("."))


def _sf_ident(name: str) -> str:
    """A database or schema name as typed by the user: plain names as they are, anything else in quotes."""
    name = name.strip()
    return name if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_$]*|"[^"]+"', name) else '"' + name.replace('"', '""') + '"'


def _sf_list(cur, src: dict) -> list[dict]:
    """Tables and views by name. SHOW reads Snowflake's catalogue only: it needs no warehouse and answers in
    seconds where a query on information_schema of a large database can run for minutes."""
    db, schema = (src.get("database") or "").strip(), (src.get("schema") or "").strip()
    if schema:
        scope = "SCHEMA " + ".".join(_sf_ident(x) for x in (db, schema) if x)
    elif db:
        scope = "DATABASE " + _sf_ident(db)
    else:
        scope = "ACCOUNT"
    cur.execute(f"SHOW OBJECTS IN {scope}")
    at = {d[0].lower(): i for i, d in enumerate(cur.description)}
    out = []
    for r in cur.fetchall():
        if r[at["schema_name"]] == "INFORMATION_SCHEMA":
            continue
        rows = r[at["rows"]] if "rows" in at else None
        out.append({"name": f"{r[at['schema_name']]}.{r[at['name']]}", "rows": rows if isinstance(rows, int) and r[at["kind"]] == "TABLE" else None})
    return sorted(out, key=lambda t: t["name"])


def _sf_tables(src: dict) -> list[dict]:
    conn = _sf(src)
    try:
        return _sf_list(conn.cursor(), src)
    except Exception as err:
        raise SourceError(f"Snowflake could not list the tables: {str(err).strip().splitlines()[0]}") from err
    finally:
        conn.close()


def _sf_test(src: dict) -> dict:
    """Sign in and say what the session may use. Reads no table."""
    conn = _sf(src)
    try:
        cur = conn.cursor()
        cur.execute("SELECT CURRENT_ROLE(), CURRENT_WAREHOUSE(), CURRENT_DATABASE(), CURRENT_SCHEMA()")
        role, wh, db, schema = cur.fetchone()
        said = f"Signed in as role {role}."
        for what, want, got in (("warehouse", src.get("warehouse"), wh), ("database", src.get("database"), db), ("schema", src.get("schema"), schema)):
            if want and not got:
                raise SourceError(f"{said} But the {what} {want} cannot be used: it does not exist or this role may not use it.")
        try:
            found = _sf_list(cur, src)
        except Exception as err:
            raise SourceError(f"{said} But the tables could not be listed: {str(err).strip().splitlines()[0]}") from err
        place = ".".join(x for x in (db, schema if src.get("schema") else None) if x) or "the account"
        return {"ok": True, "detail": f"{said} {len(found)} table{'' if len(found) == 1 else 's'} and views can be read in {place}." + ("" if wh else " No warehouse is set: reading rows will fail without one.")}
    except SourceError:
        raise
    except Exception as err:
        raise SourceError(f"Snowflake answered: {str(err).strip().splitlines()[0]}") from err
    finally:
        conn.close()


def _sf_col(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _sf_from(table: str | None, query: str | None) -> str:
    return f"({_one_statement(query)}) AS q" if query else _sf_name(table)


def _sf_profile(src: dict, table: str | None, query: str | None, columns: list[str], sample: int | None = None) -> dict:
    """Row count and the number of different values per column, in one pass. Approximate, which is far cheaper on large tables."""
    conn = _sf(src)
    try:
        cur = conn.cursor()
        source = _sf_from(table, query)
        if sample:                                   # only the first rows: quick on any table, and enough to tell a short list from an identifier
            source = f"(SELECT {', '.join(_sf_col(c) for c in columns)} FROM {source} LIMIT {int(sample)}) AS s"
        cur.execute("SELECT COUNT(*), " + ", ".join(f"APPROX_COUNT_DISTINCT({_sf_col(c)})" for c in columns) + f" FROM {source}")
        row = cur.fetchone()
        return {"rows": row[0], "approx": True, "counts": dict(zip(columns, row[1:]))}
    except SourceError:
        raise
    except Exception as err:
        raise SourceError(f"Snowflake could not run that: {str(err).strip().splitlines()[0]}") from err
    finally:
        conn.close()


def _sf_read(src: dict, table: str | None, query: str | None, limit: int | None, columns: list[str] | None = None):
    conn = _sf(src)
    try:
        cur = conn.cursor()
        what = "DISTINCT " + ", ".join(_sf_col(c) for c in columns) if columns else "*"
        sql = f"SELECT {what} FROM {_sf_from(table, query)}"
        if limit:
            sql += f" LIMIT {int(limit)}"
        cur.execute(sql)
        return [d[0] for d in cur.description], cur.fetchall()
    except SourceError:
        raise
    except Exception as err:
        raise SourceError(f"Snowflake could not run that: {str(err).strip().splitlines()[0]}") from err
    finally:
        conn.close()


# ---------------------------------------------------------------- Oracle and Databricks
# Both speak the Python database interface, so reading and counting are written once. What differs is how to
# connect, how a name is quoted, how the first rows are asked for, and where the list of tables comes from.

def _first_line(err: Exception) -> str:
    return (str(err).strip().splitlines() or [type(err).__name__])[0]


class _Oracle:
    name = "Oracle"

    def connect(self, src: dict):
        oracledb = _need("oracledb", "Connecting to Oracle")
        oracledb.defaults.fetch_lobs = False         # long texts arrive as text, not as handles
        try:
            conn = oracledb.connect(user=src.get("user") or None, password=src.get("password") or None, host=src.get("host") or "localhost",
                                    port=int(src.get("port") or 1521), service_name=src.get("service") or None, tcp_connect_timeout=15)
            conn.call_timeout = 120_000
            conn.cursor().execute("SET TRANSACTION READ ONLY")
            return conn
        except Exception as err:
            raise SourceError(f"Could not connect to Oracle: {_first_line(err)}", 502) from err

    def col(self, name: str) -> str:
        return '"' + name.replace('"', '""') + '"'

    def table(self, name: str) -> str:
        return ".".join(self.col(part) for part in name.split(".", 1))

    def sub(self, query: str) -> str:
        return f"({query}) q"                        # Oracle takes no AS before the name of a subquery

    def first(self, sql: str, n: int) -> str:
        return f"{sql} FETCH FIRST {int(n)} ROWS ONLY"

    def distinct(self, col: str) -> str:
        return f"COUNT(DISTINCT {col})"

    approx = False

    def tables(self, cur, src: dict) -> list[dict]:
        owner = (src.get("schema") or "").strip()
        if owner:
            cur.execute("SELECT owner, table_name, num_rows FROM all_tables WHERE owner = :o UNION ALL SELECT owner, view_name, NULL FROM all_views WHERE owner = :o ORDER BY 1, 2",
                        o=owner if owner.startswith('"') else owner.upper())
        else:                                        # every schema that is not Oracle's own
            cur.execute("SELECT t.owner, t.table_name, t.num_rows FROM all_tables t JOIN all_users u ON u.username = t.owner WHERE u.oracle_maintained = 'N' "
                        "UNION ALL SELECT v.owner, v.view_name, NULL FROM all_views v JOIN all_users u ON u.username = v.owner WHERE u.oracle_maintained = 'N' ORDER BY 1, 2")
        return [{"name": f"{o}.{t}", "rows": n} for o, t, n in cur.fetchall()]

    def who(self, cur, src: dict) -> str:
        cur.execute("SELECT SYS_CONTEXT('USERENV', 'SESSION_USER'), SYS_CONTEXT('USERENV', 'SERVICE_NAME') FROM dual")
        user, service = cur.fetchone()
        return f"Signed in as {user} on {service}."


class _Databricks:
    name = "Databricks"

    def connect(self, src: dict):
        sql = _need("databricks.sql", "Connecting to Databricks")
        host = (src.get("host") or "").strip().removeprefix("https://").strip("/")
        if not host or not src.get("http_path"):
            raise SourceError("Give the server hostname and the HTTP path of the SQL warehouse (both are on its Connection details tab).")
        try:
            return sql.connect(server_hostname=host, http_path=src["http_path"].strip(), access_token=src.get("password") or None,
                               catalog=src.get("catalog") or None, schema=src.get("schema") or None, _socket_timeout=120)
        except Exception as err:
            raise SourceError(f"Could not connect to Databricks: {_first_line(err)}", 502) from err

    def col(self, name: str) -> str:
        return "`" + name.replace("`", "``") + "`"

    def table(self, name: str) -> str:
        return ".".join(self.col(part) for part in name.split(".", 1))

    def sub(self, query: str) -> str:
        return f"({query}) AS q"

    def first(self, sql: str, n: int) -> str:
        return f"{sql} LIMIT {int(n)}"

    def distinct(self, col: str) -> str:
        return f"approx_count_distinct({col})"

    approx = True

    def tables(self, cur, src: dict) -> list[dict]:
        catalog, schema = (src.get("catalog") or "").strip(), (src.get("schema") or "").strip()
        if schema:
            cur.execute("SHOW TABLES IN " + ".".join(self.col(x) for x in (catalog, schema) if x))
            at = {d[0].lower(): i for i, d in enumerate(cur.description)}
            return sorted(({"name": f"{schema}.{r[at['tablename']]}", "rows": None} for r in cur.fetchall() if not r[at["istemporary"]]), key=lambda t: t["name"])
        if not catalog:
            raise SourceError("Give a catalog, or a catalog and a schema, so the tables can be listed.")
        cur.execute(f"SELECT table_schema, table_name FROM {self.col(catalog)}.information_schema.tables WHERE table_schema <> 'information_schema' ORDER BY 1, 2")
        return [{"name": f"{s_}.{t}", "rows": None} for s_, t in cur.fetchall()]

    def who(self, cur, src: dict) -> str:
        cur.execute("SELECT current_user(), current_catalog(), current_schema()")
        user, catalog, schema = cur.fetchone()
        return f"Signed in as {user} ({catalog}.{schema})."


_DIALECTS = {"oracle": _Oracle(), "databricks": _Databricks()}


def _d_from(d, table: str | None, query: str | None) -> str:
    return d.sub(_one_statement(query)) if query else d.table(table)


def _d_run(d, src: dict, work):
    """Connect, do `work(cursor)`, and say in plain words what went wrong if it does."""
    conn = d.connect(src)
    try:
        return work(conn.cursor())
    except SourceError:
        raise
    except Exception as err:
        raise SourceError(f"{d.name} could not run that: {_first_line(err)}") from err
    finally:
        try:
            conn.close()
        except Exception:                            # noqa: S110  (closing a connection that already broke)
            pass


def _d_read(d, src: dict, table: str | None, query: str | None, limit: int | None, columns: list[str] | None):
    def work(cur):
        what = "DISTINCT " + ", ".join(d.col(c) for c in columns) if columns else "*"
        sql = f"SELECT {what} FROM {_d_from(d, table, query)}"
        cur.execute(d.first(sql, limit) if limit else sql)
        return [c[0] for c in cur.description], [tuple(r) for r in cur.fetchall()]
    return _d_run(d, src, work)


def _d_profile(d, src: dict, table: str | None, query: str | None, columns: list[str], sample: int | None) -> dict:
    def work(cur):
        source = _d_from(d, table, query)
        if sample:
            source = d.sub(d.first(f"SELECT {', '.join(d.col(c) for c in columns)} FROM {source}", sample))
        cur.execute("SELECT COUNT(*), " + ", ".join(d.distinct(d.col(c)) for c in columns) + f" FROM {source}")
        row = tuple(cur.fetchone())
        return {"rows": row[0], "approx": d.approx, "counts": dict(zip(columns, row[1:]))}
    return _d_run(d, src, work)


def _d_test(d, src: dict) -> dict:
    def work(cur):
        said = d.who(cur, src)
        try:
            found = d.tables(cur, src)
        except SourceError:
            raise
        except Exception as err:
            raise SourceError(f"{said} But the tables could not be listed: {_first_line(err)}") from err
        return {"ok": True, "detail": f"{said} {len(found)} table{'' if len(found) == 1 else 's'} and views can be read."}
    return _d_run(d, src, work)


# ---------------------------------------------------------------- the same three questions for every source

_READ_ONLY_RE = re.compile(r"^\s*(?:--[^\n]*\n\s*)*(SELECT|WITH)\b", re.I)


def _one_statement(query: str) -> str:
    """A query typed by the user: one read statement, nothing after it."""
    q = query.strip().rstrip(";").strip()
    if ";" in q or not _READ_ONLY_RE.match(q):
        raise SourceError("Give one SELECT statement (it may start with WITH). Nothing is ever written to the source.")
    return q


def tables(src: dict) -> list[dict]:
    kind = src.get("type")
    if kind == "file":
        return _file_tables(src)
    if kind == "postgres":
        return _pg_tables(src)
    if kind == "snowflake":
        return _sf_tables(src)
    if kind in _DIALECTS:
        return _d_run(_DIALECTS[kind], src, lambda cur: _DIALECTS[kind].tables(cur, src))
    raise SourceError("Unknown kind of data source.")


def _project(cols: list[str], rows: list[tuple], columns: list[str], limit: int | None):
    """Only some columns of rows already read, each different combination once."""
    gone = [c for c in columns if c not in cols]
    if gone:
        raise SourceError(f"The source has no column {', '.join(gone)} (any more). Its columns are: {', '.join(cols)}.")
    at = [cols.index(c) for c in columns]
    out = list(dict.fromkeys(tuple(r[i] for i in at) for r in rows))
    return columns, out[:limit] if limit else out


def read(src: dict, table: str | None = None, query: str | None = None, limit: int | None = None,
         columns: list[str] | None = None) -> tuple[list[str], list[tuple]]:
    """(column names, rows) of a table, or of a query where the source understands SQL.

    With `columns`, only those are read and each different combination of their values comes once: a list of
    values is a few hundred rows even where the table has millions."""
    kind = src.get("type")
    if not table and not query:
        raise SourceError("Choose a table.")
    columns = list(dict.fromkeys(columns)) if columns else None
    if kind == "file":
        cols, rows = _file_read(src, table, None if columns else limit)
        return _project(cols, rows, columns, limit) if columns else (cols, rows)
    if kind == "postgres":
        return _pg_read(src, table, query, limit, columns)
    if kind == "snowflake":
        return _sf_read(src, table, query, limit, columns)
    if kind in _DIALECTS:
        return _d_read(_DIALECTS[kind], src, table, query, limit, columns)
    raise SourceError("Unknown kind of data source.")


def profile(src: dict, table: str | None, query: str | None, columns: list[str], sample: int | None = None) -> dict:
    """How many rows there are and how many different values each of the columns has.
    With `sample`, only that many rows are looked at (the first the source delivers); the answer says so."""
    out = _profile(src, table, query, columns, sample)
    out["sample"] = sample if sample and out["rows"] >= sample else None      # a smaller table was counted whole
    return out


def _profile(src: dict, table: str | None, query: str | None, columns: list[str], sample: int | None) -> dict:
    kind = src.get("type")
    columns = list(dict.fromkeys(columns))
    if not columns or (not table and not query):
        raise SourceError("Choose a table and the columns to count.")
    if kind == "file":
        cols, rows = _file_read(src, table, None)
        gone = [c for c in columns if c not in cols]
        if gone:
            raise SourceError(f"The source has no column {', '.join(gone)}.")
        return {"rows": len(rows), "approx": False,
                "counts": {c: len({r[cols.index(c)] for r in rows if r[cols.index(c)] not in (None, "")}) for c in columns}}
    if kind == "postgres":
        return _pg_profile(src, table, query, columns, sample)
    if kind == "snowflake":
        return _sf_profile(src, table, query, columns, sample)
    if kind in _DIALECTS:
        return _d_profile(_DIALECTS[kind], src, table, query, columns, sample)
    raise SourceError("Unknown kind of data source.")


def test(src: dict) -> dict:
    if src.get("type") == "snowflake":
        return _sf_test(src)
    if src.get("type") in _DIALECTS:
        return _d_test(_DIALECTS[src["type"]], src)
    found = tables(src)
    return {"ok": True, "detail": f"Connected: {len(found)} table{'' if len(found) == 1 else 's'} can be read."}


# ---------------------------------------------------------------- looking a table over (for suggestions)

def _kind_of(value) -> str:
    """What a value read from a source is, as far as suggestions care: text, a whole number, another number, a date."""
    import datetime
    import decimal
    if isinstance(value, bool):
        return "text"
    if isinstance(value, int):
        return "int"
    if isinstance(value, decimal.Decimal):
        return "int" if value == value.to_integral_value() else "number"
    if isinstance(value, float):
        return "number"
    if isinstance(value, (datetime.date, datetime.time, datetime.datetime)):
        return "date"
    if isinstance(value, (bytes, bytearray, memoryview, dict, list)):
        return "other"
    return "text"


def _columns_from_rows(src: dict, table: str) -> list[dict]:
    cols, rows = read(src, table, None, 30)
    out = []
    for i, name in enumerate(cols):
        kinds = {_kind_of(r[i]) for r in rows if r[i] is not None and r[i] != ""}
        kind = "number" if "number" in kinds else next(iter(kinds)) if len(kinds) == 1 else "text"
        out.append({"name": name, "type": kind, "comment": ""})
    return out


def _sf_columns(src: dict, table: str) -> list[dict]:
    """Names, kinds and comments from Snowflake's catalogue: no warehouse is used."""
    import json
    conn = _sf(src)
    try:
        cur = conn.cursor()
        try:
            cur.execute(f"SHOW COLUMNS IN TABLE {_sf_name(table)}")
        except Exception:                            # a view is asked for by another word
            cur.execute(f"SHOW COLUMNS IN VIEW {_sf_name(table)}")
        at = {d[0].lower(): i for i, d in enumerate(cur.description)}
        out = []
        for r in cur.fetchall():
            try:
                t = json.loads(r[at["data_type"]])
            except (ValueError, TypeError):
                t = {}
            base = str(t.get("type") or "").upper()
            kind = ("text" if base in ("TEXT", "BOOLEAN") else "int" if base == "FIXED" and not t.get("scale") else "number" if base in ("FIXED", "REAL")
                    else "date" if base.startswith(("DATE", "TIME")) else "other" if base else "text")
            out.append({"name": r[at["column_name"]], "type": kind, "comment": (r[at["comment"]] or "") if "comment" in at else ""})
        return out
    finally:
        conn.close()


def _pg_columns(src: dict, table: str) -> list[dict]:
    conn = _pg(src)
    try:
        schema, _, name = table.rpartition(".")
        cur = conn.cursor()
        cur.execute("SELECT c.column_name, c.data_type, COALESCE(c.numeric_scale, 0), col_description(format('%%I.%%I', c.table_schema, c.table_name)::regclass, c.ordinal_position) "
                    "FROM information_schema.columns c WHERE c.table_name = %s AND (%s = '' OR c.table_schema = %s) ORDER BY c.ordinal_position", (name, schema, schema))
        out = []
        for col, dtype, scale, comment in cur.fetchall():
            d = dtype.lower()
            kind = ("int" if d in ("smallint", "integer", "bigint") or (d == "numeric" and not scale) else "number" if d in ("numeric", "real", "double precision", "money")
                    else "date" if d.startswith(("date", "time", "interval")) else "text" if "char" in d or d in ("text", "boolean", "uuid") else "other")
            out.append({"name": col, "type": kind, "comment": comment or ""})
        return out
    finally:
        conn.close()


def columns(src: dict, table: str) -> list[dict]:
    """The columns of a table: name, kind (text, int, number, date, other) and the comment the database holds for it.
    Where the catalogue cannot be asked, the kinds are read off the first rows."""
    kind = src.get("type")
    try:
        if kind == "snowflake":
            return _sf_columns(src, table) or _columns_from_rows(src, table)
        if kind == "postgres":
            return _pg_columns(src, table) or _columns_from_rows(src, table)
    except SourceError:
        raise
    except Exception:                                # the catalogue said no: the rows still tell
        pass
    return _columns_from_rows(src, table)


def _clean(values) -> list[str]:
    return sorted({str(v).strip() for v in values if v is not None and str(v).strip() != ""})


def sample_values(src: dict, table: str, cols: list[str], sample: int, cap: int) -> dict[str, list[str] | None]:
    """The different values of each column in the first `sample` rows. None for a column with more than `cap`."""
    import json
    kind = src.get("type")
    if not cols:
        return {}
    cut = lambda vals: None if len(vals) > cap else vals                # noqa: E731
    if kind == "file":
        names, rows = _file_read(src, table, sample)
        return {c: cut(_clean(r[names.index(c)] for r in rows)) for c in cols}
    out: dict[str, list[str] | None] = {}
    if kind == "snowflake":
        conn = _sf(src)
        try:
            cur = conn.cursor()
            for i in range(0, len(cols), 25):        # all columns of a batch in one pass over the same first rows
                part = cols[i:i + 25]
                picked = ", ".join(_sf_col(c) for c in part)
                cur.execute("SELECT " + ", ".join(f"ARRAY_AGG(DISTINCT {_sf_col(c)}::VARCHAR)" for c in part) + f" FROM (SELECT {picked} FROM {_sf_from(table, None)} LIMIT {int(sample)}) AS s")
                row = cur.fetchone()
                for c, v in zip(part, row):
                    out[c] = cut(_clean(json.loads(v) if isinstance(v, str) else (v or [])))
            return out
        except Exception as err:
            raise SourceError(f"Snowflake could not run that: {str(err).strip().splitlines()[0]}") from err
        finally:
            conn.close()
    if kind == "postgres":
        psycopg = _need("psycopg", "Connecting to PostgreSQL")
        conn = _pg(src)
        try:
            cur = conn.cursor()
            ident = lambda c: psycopg.sql.Identifier(c)                 # noqa: E731
            for i in range(0, len(cols), 25):
                part = cols[i:i + 25]
                q = psycopg.sql.SQL("SELECT {aggs} FROM (SELECT {cols} FROM {src} LIMIT {n}) AS s").format(
                    aggs=psycopg.sql.SQL(", ").join(psycopg.sql.SQL("array_agg(DISTINCT {}::text)").format(ident(c)) for c in part),
                    cols=psycopg.sql.SQL(", ").join(ident(c) for c in part), src=_pg_from(psycopg, table, None), n=psycopg.sql.Literal(int(sample)))
                cur.execute(q)
                for c, v in zip(part, cur.fetchone()):
                    out[c] = cut(_clean(v or []))
            return out
        except Exception as err:
            raise SourceError(f"PostgreSQL could not run that: {_first_line(err)}") from err
        finally:
            conn.close()
    if kind in _DIALECTS:
        d = _DIALECTS[kind]

        def work(cur):
            for c in cols:
                inner = d.sub(d.first(f"SELECT {d.col(c)} FROM {d.table(table)}", sample))
                cur.execute(d.first(f"SELECT DISTINCT {d.col(c)} FROM {inner}", cap + 1))
                out[c] = cut(_clean(r[0] for r in cur.fetchall()))
            return out
        return _d_run(d, src, work)
    raise SourceError("Unknown kind of data source.")
