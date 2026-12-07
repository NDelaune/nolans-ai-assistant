"""Create a small SQLite reporting snapshot with fictional sales. Never overwrites a file."""
import sqlite3
from contextlib import closing
from pathlib import Path
import sys


def create(path):
    with path.open("xb"):
        pass
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE sales (region TEXT NOT NULL, month TEXT NOT NULL, amount_cents INTEGER NOT NULL)")
        conn.executemany("INSERT INTO sales VALUES (?, ?, ?)", [
            ("East", "2026-01", 2500), ("West", "2026-01", 2000),
            ("East", "2026-02", 1500), ("West", "2026-02", 3000),
        ])


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("sample-sales.sqlite3")
    create(target)
    print(f"Created {target}. East totals 4,000 cents; West totals 5,000 cents.")
