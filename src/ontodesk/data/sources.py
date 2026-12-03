"""Data sources the instance data is read from: a CSV or Excel file, PostgreSQL, Snowflake. Always read-only.

Every source answers the same three questions: is it reachable, which tables does it have, and what are the rows
of one table (or of a query). The database drivers are optional parts of the app and are only loaded when used."""

from __future__ import annotations

import csv
from pathlib import Path
import re

from ontodesk.core import store
from ontodesk.core.store import ApiError

TYPES = ("file", "postgres", "snowflake")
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


def _pg_read(src: dict, table: str | None, query: str | None, limit: int | None):
    psycopg = _need("psycopg", "Connecting to PostgreSQL")
    with _pg(src) as conn:
        if query:
            sql = psycopg.sql.SQL("SELECT * FROM ({}) AS q").format(psycopg.sql.SQL(_one_statement(query)))
        else:
            sql = psycopg.sql.SQL("SELECT * FROM {}").format(psycopg.sql.Identifier(*table.split(".", 1)))
        if limit:
            sql += psycopg.sql.SQL(" LIMIT {}").format(psycopg.sql.Literal(int(limit)))
        try:
            cur = conn.execute(sql)
            return [d.name for d in cur.description], cur.fetchall()
        except Exception as err:
            raise SourceError(f"PostgreSQL could not run that: {str(err).strip().splitlines()[0]}") from err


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


def _sf_tables(src: dict) -> list[dict]:
    conn = _sf(src)
    try:
        cur = conn.cursor()
        cur.execute("SELECT table_schema, table_name, row_count FROM information_schema.tables WHERE table_schema <> 'INFORMATION_SCHEMA' ORDER BY 1, 2")
        return [{"name": f"{s}.{t}", "rows": n} for s, t, n in cur.fetchall()]
    except Exception as err:
        raise SourceError(f"Snowflake could not list the tables: {str(err).strip().splitlines()[0]}") from err
    finally:
        conn.close()


def _sf_read(src: dict, table: str | None, query: str | None, limit: int | None):
    conn = _sf(src)
    try:
        cur = conn.cursor()
        sql = f"SELECT * FROM ({_one_statement(query)}) AS q" if query else f"SELECT * FROM {_sf_name(table)}"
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
    raise SourceError("Unknown kind of data source.")


def read(src: dict, table: str | None = None, query: str | None = None, limit: int | None = None) -> tuple[list[str], list[tuple]]:
    """(column names, rows) of a table, or of a query where the source understands SQL."""
    kind = src.get("type")
    if not table and not query:
        raise SourceError("Choose a table.")
    if kind == "file":
        return _file_read(src, table, limit)
    if kind == "postgres":
        return _pg_read(src, table, query, limit)
    if kind == "snowflake":
        return _sf_read(src, table, query, limit)
    raise SourceError("Unknown kind of data source.")


def test(src: dict) -> dict:
    found = tables(src)
    return {"ok": True, "detail": f"Connected: {len(found)} table{'' if len(found) == 1 else 's'} can be read."}
