"""Explicitly saved notes and local, bounded keyword retrieval."""
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4

MAX_NOTES = 200
MAX_HITS = 4
STOP = set(
    "the and are was were what which when who why how can could would should "
    "you your our this that these those tell about have has with from for "
    "but not show please remember recall saved memory note notes says "
    "does did give want need use into where said been will they them "
    "any there some".split()
)


class MemoryLimit(ValueError):
    pass


def query_expression(text):
    # Construct MATCH syntax from bounded literal terms, never from user's operators.
    tokens = re.findall(r"[^\W_]+", text.casefold(), re.UNICODE)
    terms = list(dict.fromkeys(x for x in tokens if 2 <= len(x) <= 40 and x not in STOP))[:16]
    return " OR ".join('"' + t + '"' for t in terms)


class Memory:
    def __init__(self, path):
        self.path = path

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=6)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS notes (id TEXT PRIMARY KEY, title TEXT NOT NULL, "
                "body TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS note_index USING fts5(title, body, "
                "tokenize='unicode61 remove_diacritics 2')"
            )
            return conn
        except Exception:
            conn.close()
            raise

    def add(self, title, body):
        title, body = title.strip(), body.strip()
        if not title or not body or len(title) > 90 or len(body) > 2000:
            raise ValueError("Enter a title and up to 2,000 characters of note text.")
        item = {"id": uuid4().hex, "title": title, "body": body,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with closing(self.connect()) as conn, conn:
            # Serialize quota checks and index writes.
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT count(*) FROM notes").fetchone()[0] >= MAX_NOTES:
                raise MemoryLimit("Saved memory is full. Delete a note before adding another.")
            row = conn.execute(
                "INSERT INTO notes(id,title,body,created_at) VALUES(:id,:title,:body,:created_at)", item
            )
            conn.execute("INSERT INTO note_index(rowid,title,body) VALUES(?,?,?)", (row.lastrowid,title,body))
        return item

    def list(self):
        with closing(self.connect()) as conn:
            rows = conn.execute("SELECT id,title,body,created_at FROM notes ORDER BY rowid DESC").fetchall()
        return [dict(x) for x in rows]

    def delete(self, id_):
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            match = conn.execute("SELECT rowid FROM notes WHERE id=?", (id_,)).fetchone()
            if not match:
                return False
            conn.execute("DELETE FROM note_index WHERE rowid=?", (match[0],))
            conn.execute("DELETE FROM notes WHERE rowid=?", (match[0],))
            return True

    def retrieve(self, prompt):
        expression = query_expression(prompt)
        if not expression:
            return []
        with closing(self.connect()) as conn:
            rows = conn.execute(
                "SELECT n.id, n.title, snippet(note_index, 1, '', '', ' … ', 36) AS excerpt "
                "FROM note_index JOIN notes AS n ON n.rowid=note_index.rowid "
                "WHERE note_index MATCH ? ORDER BY bm25(note_index, 3.0, 1.0), n.rowid DESC LIMIT ?",
                (expression, MAX_HITS),
            ).fetchall()
        return [
            {"id": r["id"], "title": r["title"], "excerpt": r["excerpt"][:700], "citation": f"M{i}"}
            for i, r in enumerate(rows, 1)
        ]
