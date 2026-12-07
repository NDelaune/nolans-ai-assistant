"""Defensive SQLite query, attachment, privacy, and drafting regressions."""
import base64
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from assistant_app.file_safety import ScanBlocked
from assistant_app.server import create_app
from examples.make_sample_sqlite import create
from tests.login_helpers import open_session


class SqlAnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name, "sales.sqlite3")
        create(self.path)
        self.snapshot = self.path.read_bytes()
        self.model_requests = []
        self.model_sql = 'SELECT region, sum(amount_cents) AS total FROM sales GROUP BY region ORDER BY total DESC'
        self.scanned = []

        def model(request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "fixture:local"}]})
            self.model_requests.append(json.loads(request.content))
            return httpx.Response(200, json={"message": {"content": json.dumps({"sql": self.model_sql})}})

        def scan(data, suffix):
            self.scanned.append((data, suffix))

        self.app = create_app(self.temp.name, transport=httpx.MockTransport(model), scanner=scan)
        self.client, self.headers = self.authenticate(self.app)

    def authenticate(self, app):
        client = self.enterContext(TestClient(app, base_url="http://127.0.0.1"))
        return client, open_session(client)

    def schema(self, data=None):
        return self.client.post("/api/sql/schema?suffix=.sqlite3", headers=self.headers,
                                content=self.snapshot if data is None else data)

    def query(self, sql, data=None):
        return self.client.post("/api/sql/query?suffix=.sqlite3", content=self.snapshot if data is None else data,
                                headers={**self.headers, "X-SQL-Query": base64.b64encode(sql.encode()).decode()})

    def draft(self, tables):
        return self.client.post("/api/sql/draft", headers=self.headers, json={
            "model": "fixture:local", "request": "Region, then total, sort highest to lowest.",
            "tables": tables,
        })

    def test_schema_query_grouping_order_cte_and_exact_integer(self):
        schema = self.schema()
        self.assertEqual(schema.status_code, 200, schema.text)
        self.assertEqual(schema.json()["tables"][0]["columns"][2]["name"], "amount_cents")
        query = 'WITH totals AS (' + self.model_sql + ') SELECT "region" AS "Region", total FROM totals ORDER BY total DESC'
        result = self.query(query)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["columns"], ["Region", "total"])
        self.assertEqual(result.json()["rows"], [["West", "5000"], ["East", "4000"]])
        self.assertEqual(self.query("SELECT 9007199254740993").json()["rows"], [["9007199254740993"]])
        self.assertEqual(self.query('SELECT count(*) FROM sales').json()["rows"], [["4"]])
        self.assertEqual(self.query('SELECT region FROM sales WHERE region = \'no match\'').json()["rows"], [])
        self.assertEqual(self.scanned[0], (self.snapshot, ".sqlite3"))
        self.assertEqual(self.path.read_bytes(), self.snapshot)

    def test_rejects_non_snapshot_and_blocks_writes_and_nonordinary_tables(self):
        self.assertEqual(self.schema(b"not a database").status_code, 422)
        self.assertEqual(self.schema(self.snapshot[:18] + b"\x02\x02" + self.snapshot[20:]).status_code, 422)
        for sql in (
            "UPDATE sales SET amount_cents = 0",
            "WITH x AS (SELECT 1) UPDATE sales SET amount_cents = 0",
            "SELECT 1; SELECT 2",
            "PRAGMA table_list",
            "SELECT name FROM sqlite_schema",
            "SELECT * FROM pragma_table_info('sales')",
        ):
            with self.subTest(sql=sql):
                response = self.query(sql)
                self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.path.read_bytes(), self.snapshot)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("CREATE VIEW report_view AS SELECT region FROM sales")
            conn.execute("CREATE VIRTUAL TABLE documents USING fts5(body)")
        altered = self.path.read_bytes()
        self.assertEqual([t["name"] for t in self.schema(altered).json()["tables"]], ["sales"])
        for query in ("SELECT * FROM report_view", "SELECT * FROM documents", "SELECT * FROM documents_data"):
            self.assertEqual(self.query(query, altered).status_code, 422)

    def test_query_preview_caps_and_defender_failure(self):
        source = "(SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4 UNION ALL SELECT 5)"
        result = self.query(f"SELECT 'x' FROM {source} AS a CROSS JOIN {source} AS b CROSS JOIN {source} AS c")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(len(result.json()["rows"]), 100)
        self.assertTrue(result.json()["limited"])
        response = self.query("SELECT 'a' FROM sales AS a CROSS JOIN sales AS b CROSS JOIN sales AS c "
                              "CROSS JOIN sales AS d CROSS JOIN sales AS e CROSS JOIN sales AS f "
                              "CROSS JOIN sales AS g CROSS JOIN sales AS h CROSS JOIN sales AS i "
                              "CROSS JOIN sales AS j CROSS JOIN sales AS k ORDER BY a.amount_cents * k.amount_cents + j.amount_cents")
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("work or value limit", response.json()["detail"])
        response = self.query("SELECT '" + ("x" * 300) + "'")
        self.assertTrue(response.json()["cells_shortened"])

        def blocked(*_):
            raise ScanBlocked("blocked by the test scanner")

        client, headers = self.authenticate(create_app(self.temp.name, scanner=blocked))
        response = client.post("/api/sql/schema?suffix=.sqlite3", headers=headers, content=self.snapshot)
        self.assertEqual(response.status_code, 423, response.text)
        diag = client.get("/api/diagnostics", headers=headers).json()
        self.assertEqual(diag["events"][0]["code"], "ATTACHMENT_BLOCKED")

    def test_draft_uses_schema_and_request_only_and_never_queries(self):
        tables = self.schema().json()["tables"]
        self.assertFalse(self.model_requests)
        draft = self.draft(tables)
        self.assertEqual(draft.json(), {"sql": self.model_sql})
        model = self.model_requests[-1]
        context = json.loads(model["messages"][-1]["content"])
        self.assertEqual(context["schema"][0]["name"], "sales")
        self.assertNotIn("2500", model["messages"][-1]["content"])
        self.assertEqual(len(self.scanned), 1)
        self.assertEqual(self.client.get("/api/history", headers=self.headers).json()["conversations"], [])
        self.model_sql = "DROP TABLE sales"
        self.assertEqual(self.draft(tables).status_code, 422)

    @unittest.skipUnless(os.getenv("NOLAN_LIVE_SQL_MODEL"), "Set NOLAN_LIVE_SQL_MODEL to test a local model.")
    def test_live_draft_groups_and_orders_the_synthetic_snapshot(self):
        client, headers = self.authenticate(create_app(self.temp.name))
        tables = self.schema().json()["tables"]
        response = client.post("/api/sql/draft", headers=headers, json={
            "model": os.environ["NOLAN_LIVE_SQL_MODEL"], "tables": tables,
            "request": "Use sales. Show region first and the exact sum of amount_cents second named total_cents. "
                       "Group by region and sort by total_cents descending. Include all months.",
        })
        self.assertEqual(response.status_code, 200, response.text)
        result = self.query(response.json()["sql"])
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["columns"], ["region", "total_cents"])
        self.assertEqual(result.json()["rows"], [["West", "5000"], ["East", "4000"]])
