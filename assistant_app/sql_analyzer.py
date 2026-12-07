"""Bounded, local read-only queries against a selected SQLite snapshot."""
import math
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

SUFFIXES = {".db", ".sqlite", ".sqlite3"}
MAX_SQL = 4000
MAX_ROWS = 100
MAX_COLS = 48
MAX_TABLES = 32
SAFE_FUNCTIONS = frozenset("""
    abs avg coalesce count date datetime dense_rank glob group_concat ifnull instr julianday lag lead
    length like lower ltrim max min nullif rank replace round row_number rtrim strftime substr substring
    sum time total trim typeof unixepoch upper
""".split())


@contextmanager
def database(data):
    if len(data) < 100 or not data.startswith(b"SQLite format 3\x00"):
        raise ValueError("Choose a valid standalone SQLite snapshot.")
    if data[18:20] != b"\x01\x01":
        raise ValueError("This is not a standalone snapshot. Make a SQLite backup in DELETE journal mode.")
    with TemporaryDirectory(prefix="nolan-sql-") as folder:
        snapshot = Path(folder, "snapshot.sqlite3")
        snapshot.write_bytes(data)
        with closing(sqlite3.connect(snapshot.as_uri() + "?mode=ro&immutable=1", uri=True,
                                     isolation_level=None, cached_statements=0)) as conn:
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA query_only=ON")
            conn.execute("PRAGMA temp_store=MEMORY")
            conn.execute("PRAGMA mmap_size=0")
            conn.execute("PRAGMA cache_size=-2048")
            if hasattr(conn, "setconfig"):
                if hasattr(sqlite3, "SQLITE_DBCONFIG_DEFENSIVE"):
                    conn.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
                if hasattr(sqlite3, "SQLITE_DBCONFIG_ENABLE_VIEW"):
                    conn.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_VIEW, False)
            for category, cap in [
                (sqlite3.SQLITE_LIMIT_LENGTH, 512 * 1024),
                (sqlite3.SQLITE_LIMIT_SQL_LENGTH, 4 * MAX_SQL),
                (sqlite3.SQLITE_LIMIT_COLUMN, 128),
                (sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 60),
                (sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 12),
                (sqlite3.SQLITE_LIMIT_ATTACHED, 0),
                (sqlite3.SQLITE_LIMIT_LIKE_PATTERN_LENGTH, 2048),
                (sqlite3.SQLITE_LIMIT_VDBE_OP, 20000),
            ]:
                conn.setlimit(category, cap)
            deadline = time.monotonic() + 1.5
            steps = 0

            def budget():
                nonlocal steps
                steps += 1000
                return steps > 2_000_000 or time.monotonic() > deadline

            conn.set_progress_handler(budget, 1000)
            yield conn


def tables(conn):
    names = [name for schema, name, kind, *_ in conn.execute("PRAGMA main.table_list")
             if schema == "main" and kind == "table" and not name.casefold().startswith("sqlite_")]
    if len(names) > MAX_TABLES or any(len(name) > 120 for name in names):
        raise ValueError("Select a smaller reporting snapshot with up to 32 ordinary tables and short table names.")
    return sorted(names, key=str.casefold)


def describe(data):
    try:
        with database(data) as conn:
            result = []
            for name in tables(conn):
                cols = conn.execute("SELECT name, type FROM pragma_table_xinfo(?, 'main') WHERE hidden = 0", (name,))
                columns = [{"name": col[:120], "type": kind[:48]} for col, kind in cols]
                result.append({"name": name, "columns": columns[:MAX_COLS], "more_columns": len(columns) > MAX_COLS})
            return {"tables": result}
    except (sqlite3.Error, UnicodeError, MemoryError) as exc:
        raise ValueError("SQLite could not read this snapshot. Use a healthy reporting copy.") from exc


def is_read_query(sql):
    return bool(re.match(r"\s*(?:select|with)\b", sql, re.I))


def present(value):
    if value is None:
        return None, False
    if isinstance(value, bytes):
        return f"[binary: {len(value)} bytes]", False
    if isinstance(value, float) and not math.isfinite(value):
        return "[non-finite number]", False
    value = str(value)
    if len(value) > 256:
        return value[:253] + "...", True
    return value, False


def run(data, sql):
    if not sql or len(sql) > MAX_SQL or not is_read_query(sql):
        raise ValueError("Enter one read-only SELECT or WITH query, up to 4,000 characters.")
    denied = False

    def authorizer(action, name, column, schema, context):
        nonlocal denied
        if context is None or context.casefold() not in views:
            if action == sqlite3.SQLITE_SELECT:
                return sqlite3.SQLITE_OK
            # COUNT(*) and constant projections can authorize a whole-table read
            # with an empty column and no schema. Only the selected snapshot exists.
            if (action == sqlite3.SQLITE_READ and name in allowed_tables
                    and (schema == "main" or (schema is None and column == ""))):
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_FUNCTION and (column or "").casefold() in SAFE_FUNCTIONS:
                return sqlite3.SQLITE_OK
        denied = True
        return sqlite3.SQLITE_DENY

    try:
        with database(data) as conn:
            allowed_tables = frozenset(tables(conn))
            views = {name.casefold() for _, name, kind, *_ in conn.execute("PRAGMA main.table_list")
                     if kind == "view"}
            conn.set_authorizer(authorizer)
            with closing(conn.execute(sql)) as cursor:
                if not cursor.description or len(cursor.description) > MAX_COLS:
                    raise ValueError("Return at most 48 columns. Select only the columns you need.")
                headers = [col[0][:120] for col in cursor.description]
                rows, clipped, limited, chars = [], False, False, 0
                for row in cursor:
                    cells = []
                    for value in row:
                        cell, shortened = present(value)
                        clipped |= shortened
                        cells.append(cell)
                    chars += sum(len(cell) for cell in cells if cell is not None)
                    if len(rows) >= MAX_ROWS or chars > 90_000:
                        limited = True
                        break
                    rows.append(cells)
                return {"columns": headers, "rows": rows, "limited": limited, "cells_shortened": clipped}
    except (sqlite3.Error, UnicodeError, MemoryError) as exc:
        if denied:
            raise ValueError("Only read-only queries on ordinary tables and supported SQL functions are allowed.") from exc
        if getattr(exc, "sqlite_errorcode", None) in {sqlite3.SQLITE_INTERRUPT, sqlite3.SQLITE_TOOBIG}:
            raise ValueError("The query exceeded its work or value limit. Narrow the columns or filters.") from exc
        raise ValueError("SQLite could not run this query. Check the syntax, column names, and query size.") from exc
