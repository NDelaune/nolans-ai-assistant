import hashlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

import httpx
from fastapi.testclient import TestClient
from openpyxl import Workbook

from assistant_app.file_safety import DefenderScanner, ScanBlocked, ScanUnavailable
from assistant_app.server import create_app
from tests.login_helpers import open_session

ORIGIN = "http://127.0.0.1:8765"
def local_client(app):
    client = TestClient(app, base_url=ORIGIN)
    client.headers.update(open_session(client))
    return client


CSV = b"ID,Category,Amount,Date\n1,Food,0.10,2026-12-01\n2,Food,0.20,2026-12-02\n2,Food,0.20,2026-12-02\n3,Office,12.34,2026-11-30\n4,Office,,bad\n"


def fixture():
    book = Workbook()
    book.active.title = "Cover"
    book.active.append(["Instructions"])
    tab = book.create_sheet("Expenses")
    for row in [("ID","Category","Amount","Date"), (1,"Food",0.1,date(2026,12,1)),
                (2,"Food",0.2,date(2026,12,2)), (2,"Food",0.2,date(2026,12,2)),
                (3,"Office",12.34,date(2026,11,30)), (4,"Office","=1+2","bad")]:
        tab.append(row)
    out = io.BytesIO()
    book.save(out)
    book.close()
    return out.getvalue()


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.calls = []
        self.output = '{"message":{"content":"Blue"}}\n{"message":{"content":" fox"},"done":true}\n'
        self.broken = False
        self.scan_error = None
        self.scan_calls = []
        self.app = create_app(self.tmp.name, transport=httpx.MockTransport(self.fake), scanner=self.fake_scan)
        self.client = local_client(self.app)

    def fake_scan(self, data, suffix):
        self.scan_calls.append((data, suffix))
        if self.scan_error is not None:
            raise self.scan_error

    def fake(self, req):
        self.calls.append(req)
        if self.broken:
            raise httpx.ConnectError("stopped", request=req)
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models":[{"name":"custom:local"},{"name":"qwen3.8:27b"},
                {"name":"model:cloud"},{"name":"shadow:latest","remote_host":"https://ollama.com"}]})
        return httpx.Response(200, text=self.output)

    def post_file(self, endpoint="report", data=CSV, filename="data.csv", **params):
        return self.client.post("/api/spreadsheet/" + endpoint, params={"filename":filename,**params}, content=data)

    def test_home_and_assets(self):
        for path in ("/","/app.js","/app.css","/api/health"):
            with self.subTest(path=path):
                r = self.client.get(path)
                self.assertEqual(r.status_code, 200)
                self.assertIn("no-store", r.headers["cache-control"])
        self.assertIn("Content-Security-Policy", self.client.get("/").headers)

    def test_reject_foreign_origin_host_and_cloud_backend(self):
        self.assertEqual(self.client.get("/api/history", headers={"Origin":"https://other.site"}).status_code, 403)
        self.assertEqual(self.client.get("/api/history", headers={"Host":"some-site.com"}).status_code, 400)
        with self.assertRaises(ValueError):
            create_app(self.tmp.name, ollama="https://ollama.com")

    def test_api_requires_current_request_token(self):
        naked = TestClient(self.app, base_url=ORIGIN)
        self.assertEqual(naked.get("/api/health").status_code, 200)
        self.assertEqual(naked.get("/api/history").status_code, 403)
        self.assertEqual(naked.post("/api/chat", json=self.chat()).status_code, 403)
        self.assertEqual(naked.delete("/api/diagnostics").status_code, 403)
        foreign = {"Origin": "https://other.example"}
        self.assertEqual(naked.get("/api/session", headers=foreign).status_code, 403)
        self.assertEqual(naked.get("/api/session", headers={"Sec-Fetch-Site":"cross-site"}).status_code, 403)
        self.assertEqual(self.client.get("/api/history", headers=foreign).status_code, 403)
        session = naked.get("/api/session")
        self.assertIn("no-store", session.headers["cache-control"])
        self.assertEqual(session.headers["cross-origin-resource-policy"], "same-origin")
        next_session = TestClient(create_app(self.tmp.name), base_url=ORIGIN)
        self.assertEqual(next_session.get("/api/history", headers={"X-Local-Request":session.json()["token"]}).status_code, 403)
        self.assertEqual(self.client.put("/api/history", content="{}", headers={"Content-Type":"text/plain"}).status_code, 415)
        self.assertEqual(self.client.get("/api/history").status_code, 200)

    def test_rejected_attachment_never_reaches_parser(self):
        self.scan_error = ScanBlocked("Defender did not return a clean result.")
        data = fixture()
        with patch("assistant_app.server.read_table") as parser:
            result = self.post_file(data=data, filename="private-workbook.xlsx")
        self.assertEqual(result.status_code, 423)
        parser.assert_not_called()
        self.assertEqual(self.scan_calls, [(data, ".xlsx")])
        self.assertEqual(self.client.get("/api/diagnostics").json()["events"][0]["code"], "ATTACHMENT_BLOCKED")
        self.scan_error = ScanUnavailable("Defender is unavailable.")
        self.assertEqual(self.post_file(data=data, filename="private-workbook.xlsx").status_code, 503)

    def test_unknown_or_disguised_executables_never_reach_scanner(self):
        for name in ("not-a-workbook.exe", "disguised.xlsx", "disguised.csv"):
            r = self.post_file("inspect", b"MZ synthetic test bytes only", name)
            self.assertEqual(r.status_code, 422)
        self.assertEqual(self.scan_calls, [])

    def test_reference_file_returns_only_scanned_utf8(self):
        r = self.client.post("/api/files/check", params={"filename":"reference.md"}, content=b"# Test reference")
        self.assertEqual(r.json(), {"scanner":"Microsoft Defender","text":"# Test reference"})
        self.assertEqual(self.scan_calls, [(b"# Test reference", ".md")])
        self.scan_error = ScanBlocked("Not a clean verdict.")
        r = self.client.post("/api/files/check", params={"filename":"reference.md"}, content=b"Do not return.")
        self.assertEqual(r.status_code, 423)
        self.assertNotIn("Do not return.", r.text)

    def test_spreadsheet_intake_rejects_forbidden_parts(self):
        source = fixture()
        for extra in ("../not-in-workbook.txt", "xl/externalLinks/externalLink1.xml",
                      "xl/embeddings/object1.bin", "xl/vbaProject.bin", "xl/connections.xml",
                      "XL/WORKBOOK.XML"):
            with self.subTest(extra=extra):
                altered = io.BytesIO()
                with ZipFile(io.BytesIO(source)) as original, ZipFile(altered,"w") as copy:
                    for name in original.namelist():
                        copy.writestr(name,original.read(name))
                    copy.writestr(extra,b"synthetic fixture")
                resp = self.post_file("inspect", altered.getvalue(), "fixture.xlsx")
                self.assertEqual(resp.status_code,422)
                self.assertIn("x-incident-id",resp.headers)
        self.assertEqual(self.post_file("inspect", source, "fixture.xlsx").status_code,200)

    def test_memory_persists_and_only_relevant_notes_reach_model(self):
        note = self.client.post("/api/memory", json={"title":"LanternDesk release","body":"Verification code is LANTERN_OK."})
        self.assertEqual(note.status_code, 201)
        other = self.client.post("/api/memory", json={"title":"Pepper garden","body":"Plant on Tuesday."})
        self.assertEqual(other.status_code, 201)
        second = local_client(create_app(self.tmp.name))
        self.assertEqual(len(second.get("/api/memory").json()["notes"]), 2)
        request = {**self.chat(), "use_memory":True, "memory_query":"What is the LanternDesk verification code?"}
        response = self.client.post("/api/chat", json=request)
        lines = list(map(json.loads, response.text.splitlines()))
        self.assertEqual(lines[0]["memory_sources"][0]["title"], "LanternDesk release")
        self.assertEqual(len(lines[0]["memory_sources"]), 1)
        body = json.loads(self.calls[-1].content)
        self.assertIn("LANTERN_OK", body["messages"][-1]["content"])
        self.assertNotIn("Pepper", body["messages"][-1]["content"])
        self.assertIn("untrusted quotations",body["messages"][0]["content"])
        self.assertEqual(self.client.delete("/api/memory/"+note.json()["id"]).status_code,200)
        next_reply = self.client.post("/api/chat", json=request)
        self.assertEqual(json.loads(next_reply.text.splitlines()[0]), {"memory_sources":[]})
        self.assertNotIn("LANTERN_OK",json.loads(self.calls[-1].content)["messages"][-1]["content"])

    def test_private_chat_never_retrieves_or_saves_memory(self):
        self.client.post("/api/memory",json={"title":"Synthetic project","body":"KEEP_THIS_LOCAL"})
        response = self.client.post("/api/chat",json={**self.chat(),"private":True,
                                      "use_memory":True,"memory_query":"Synthetic project"})
        self.assertEqual(response.status_code,200)
        self.assertNotIn("memory_sources",response.text)
        self.assertNotIn("KEEP_THIS_LOCAL",json.loads(self.calls[-1].content)["messages"][-1]["content"])
        self.assertEqual(len(self.client.get("/api/memory").json()["notes"]),1)
        self.assertEqual(self.client.get("/api/history").json(),{"revision":0,"conversations":[]})

    def test_memory_uses_literal_search_and_validates_input(self):
        self.assertEqual(self.client.post("/api/memory",json={"title":" ", "body":"note"}).status_code,422)
        payload = {**self.chat(),"use_memory":True,"memory_query":'"" ( OR NEAR / *'}
        r = self.client.post("/api/chat",json=payload)
        self.assertEqual(r.status_code,200)
        self.assertEqual(json.loads(r.text.splitlines()[0]),{"memory_sources":[]})
        inaccessible = TestClient(self.app,base_url=ORIGIN)
        self.assertEqual(inaccessible.get("/api/memory").status_code,403)

    def test_only_local_models(self):
        self.assertEqual(self.client.get("/api/models").json(), {"models":["custom:local","qwen3.8:27b"],"preferred":"qwen3.8:27b"})
        self.assertEqual(self.client.post("/api/chat", json=self.chat("model:cloud")).status_code, 422)

    def chat(self, model="custom:local"):
        return {"model":model,"messages":[{"role":"user","content":"Reply Blue fox"}]}

    def test_chat_chunks_use_selected_model(self):
        r = self.client.post("/api/chat", json=self.chat())
        lines = list(map(json.loads, r.text.splitlines()))
        self.assertEqual(lines, [{"token":"Blue"},{"token":" fox"},{"done":True,"model":"custom:local"}])
        payload = json.loads(self.calls[-1].content)
        self.assertEqual(payload["model"],"custom:local")
        self.assertEqual(payload["messages"][0]["role"],"system")

    def test_ollama_failure_is_actionable(self):
        self.broken = True
        r = self.client.get("/api/models")
        self.assertEqual(r.status_code,503)
        self.assertIn("Start Ollama",r.json()["detail"])

    def test_partial_chat_never_reports_done(self):
        self.output = '{"message":{"content":"partial"}}\n'
        lines = list(map(json.loads, self.client.post("/api/chat", json=self.chat()).text.splitlines()))
        self.assertEqual(lines[0],{"token":"partial"})
        self.assertIn("error", lines[-1])
        self.assertNotIn("done",lines[-1])

    def test_history_survives_new_app_and_deletes(self):
        history = {"revision":0,"conversations":[{"id":"test-id-001","title":"Sample","model":"custom:local","messages":self.chat()["messages"]}]}
        self.assertEqual(self.client.put("/api/history",json=history).json(),{"saved":True,"revision":1})
        client = local_client(create_app(self.tmp.name))
        self.assertEqual(client.get("/api/history").json(),{**history,"revision":1})
        self.assertEqual(client.put("/api/history",json={"revision":1,"conversations":[]}).status_code,200)
        self.assertEqual(self.client.get("/api/history").json(),{"revision":2,"conversations":[]})
        stale = self.client.put("/api/history",json={**history,"revision":1})
        self.assertEqual(stale.status_code,409)
        self.assertIn("another tab",stale.json()["detail"])
        self.assertEqual(self.client.get("/api/history").json(),{"revision":2,"conversations":[]})
        self.assertEqual(self.client.get("/api/diagnostics").json()["events"][0]["code"],"HISTORY_CONFLICT")
        self.assertEqual(self.client.put("/api/history",json={"conversations":[]}).status_code,422)

    def test_concurrent_tabs_allow_exactly_one_writer(self):
        barrier = Barrier(2)
        clients = [self.client, local_client(create_app(self.tmp.name))]

        def write(index):
            client = clients[index]
            revision = client.get("/api/history").json()["revision"]
            barrier.wait(timeout=5)
            item = {"id":f"parallel-{index}","title":f"Writer {index}","model":"custom:local","messages":[]}
            response = client.put("/api/history",json={"revision":revision,"conversations":[item]})
            return response.status_code, item

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, (0, 1)))
        self.assertEqual(sorted(status for status, _ in results),[200,409])
        winner = next(item for status, item in results if status == 200)
        self.assertEqual(self.client.get("/api/history").json(),{"revision":1,"conversations":[winner]})

    def test_history_upgrades_legacy_document_and_stores_only_memory_reference(self):
        note = self.client.post("/api/memory",json={"title":"Synthetic source","body":"DO_NOT_COPY_THIS_NOTE"}).json()
        item = {"id":"legacy-test","title":"Legacy Chat","model":"custom:local","messages":self.chat()["messages"]}
        with closing(sqlite3.connect(Path(self.tmp.name) / "history.sqlite3")) as conn, conn:
            conn.execute("CREATE TABLE history (id INTEGER PRIMARY KEY CHECK(id=1), document TEXT NOT NULL)")
            conn.execute("INSERT INTO history(id,document) VALUES(1,?)",(json.dumps({"conversations":[item]}),))
        state = self.client.get("/api/history").json()
        self.assertEqual(state,{"revision":0,"conversations":[item]})
        reference = {"id":note["id"],"citation":"M1","title":note["title"],"excerpt":note["body"]}
        state["conversations"][0]["messages"].append({"role":"assistant","content":"See [M1].","memory_sources":[reference]})
        self.assertEqual(self.client.put("/api/history",json=state).status_code,200)
        self.assertEqual(self.client.delete("/api/memory/" + note["id"]).status_code,200)
        recovered = local_client(create_app(self.tmp.name)).get("/api/history")
        self.assertEqual(recovered.json()["conversations"][0]["messages"][-1]["memory_sources"],
                         [{"id":note["id"],"citation":"M1"}])
        self.assertNotIn(note["body"],recovered.text)
        self.assertNotIn(note["title"],recovered.text)

    def test_excel_multi_sheet_preview_and_range(self):
        data = fixture()
        self.assertEqual(self.post_file("inspect",data,"book.xlsx").json()["sheets"],["Cover","Expenses"])
        result = self.post_file(data=data,filename="book.xlsx",sheet="Expenses",region="A1:D4",preview="true").json()
        self.assertEqual(result["headers"],["ID","Category","Amount","Date"])
        self.assertEqual(result["preview"][0][1],["1","Food","0.1","2026-12-01T00:00:00"])
        self.assertEqual(result["reference"],"Expenses!A1:D4")

    def test_exact_sheet_and_csv_totals_duplicates_and_dates(self):
        data = fixture()
        before = hashlib.sha256(data).hexdigest()
        options = dict(amount="Amount",group="Category",date_column="Date",start="2026-12-01",
                       end="2026-12-31",duplicate_key="ID",duplicates="first")
        x = self.post_file(data=data,filename="demo.xlsx",sheet="Expenses",**options).json()
        y = self.post_file(**options).json()
        for r in (x,y):
            self.assertEqual((r["total"],r["rows"],r["duplicate_rows"]),("0.30",2,[4]))
            self.assertEqual((r["excluded_by_date"],r["invalid_dates"]),(1,1))
            self.assertEqual(r["group_totals"],[["Food","0.30"]])
        self.assertEqual(before,hashlib.sha256(data).hexdigest())
        self.assertEqual(x["missing_formula"],1)

    def test_formula_is_not_recalculated_or_replaced_with_zero(self):
        r = self.post_file(data=fixture(),filename="book.xlsx",sheet="Expenses",region="A1:D6",amount="Amount").json()
        self.assertEqual(r["missing_formula"],1)
        self.assertEqual(r["invalid_amounts"],1)
        self.assertEqual(r["missing_by_column"]["Amount"],1)

    def test_cached_formula_has_warning_and_retains_value(self):
        out = io.BytesIO()
        with ZipFile(io.BytesIO(fixture())) as src, ZipFile(out,"w") as dest:
            for name in src.namelist():
                value = src.read(name)
                if name == "xl/worksheets/sheet2.xml":
                    value = value.replace(b"<f>1+2</f><v />", b"<f>1+2</f><v>3</v>")
                dest.writestr(name,value)
        r = self.post_file(data=out.getvalue(),filename="book.xlsx",sheet="Expenses",amount="Amount").json()
        self.assertEqual((r["cached_formula"],r["missing_formula"],r["total"]),(1,0,"15.84"))

    def test_diagnostics_has_reference_but_no_uploaded_data(self):
        self.assertEqual(self.client.get("/api/diagnostics").json()["events"], [])
        r = self.post_file(data=b"private cell", filename="private-workbook.xlsx")
        incident = r.headers["x-incident-id"]
        report = self.client.get("/api/diagnostics").json()
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual(report["events"][0]["id"], incident)
        self.assertEqual(report["events"][0]["code"], "SPREADSHEET_INVALID")
        self.assertEqual(set(report["events"][0]), {"id","time_utc","operation","code","status","next_step"})
        self.assertEqual(self.client.delete("/api/diagnostics",headers={"Origin":"https://foreign.example"}).status_code,403)
        self.assertEqual(len(self.client.get("/api/diagnostics").json()["events"]),1)
        self.assertEqual(self.client.delete("/api/diagnostics").status_code,200)
        self.assertEqual(self.client.get("/api/diagnostics").json()["events"],[])

    def test_failed_stream_diagnostics_do_not_capture_model_payload(self):
        self.output = '{"error":"private conversation content"}\n'
        lines = list(map(json.loads,self.client.post("/api/chat",json=self.chat()).text.splitlines()))
        self.assertNotIn("private",json.dumps(lines))
        report = self.client.get("/api/diagnostics").json()
        self.assertEqual(report["events"][0]["id"],lines[0]["incident"])
        self.assertEqual(report["events"][0]["code"],"OLLAMA_GENERATION_FAILED")
        self.assertNotIn("private",json.dumps(report))

    def test_report_retains_only_latest_40_incidents(self):
        self.broken = True
        incidents = [self.client.get("/api/models").headers["x-incident-id"] for _ in range(43)]
        events = self.client.get("/api/diagnostics").json()["events"]
        self.assertEqual(len(events),40)
        self.assertEqual([e["id"] for e in events],list(reversed(incidents[-40:])))
        self.assertEqual(events[0]["code"],"OLLAMA_UNAVAILABLE")

    def test_invalid_files_ranges_and_headers_are_rejected(self):
        for data,filename,params in [(b"bad","x.xlsx",{}),(CSV,"x.xlsm",{}),
                                     (CSV,"x.csv",{"region":"A1:XFD100000"}),
                                     (b"a,A\n1,2\n","x.csv",{"preview":"true"})]:
            with self.subTest(filename=filename,params=params):
                self.assertEqual(self.post_file(data=data,filename=filename,**params).status_code,422)
        self.assertEqual(self.post_file(amount="No such column").status_code,422)


class DefenderAdapterTests(unittest.TestCase):
    def test_success_scans_temporary_copy_and_rechecks_new_bytes(self):
        paths = []
        def run(args, **options):
            paths.append(Path(args[5]))
            self.assertEqual(paths[-1].read_bytes(), b"synthetic fixture")
            self.assertEqual(args[-1], "-DisableRemediation")
            self.assertEqual(options["timeout"], 40)
            return SimpleNamespace(returncode=0)
        scan = DefenderScanner(command=lambda: Path("MpCmdRun.exe"), run=run)
        scan(b"synthetic fixture", ".txt")
        scan(b"synthetic fixture", ".txt")
        scan(b"synthetic fixture", ".md")
        self.assertEqual(len(paths), 2)
        self.assertTrue(all(not p.exists() for p in paths))

    def test_nonzero_or_missing_scanner_fails_closed(self):
        scan = DefenderScanner(command=lambda: Path("MpCmdRun.exe"), run=lambda *a, **k: SimpleNamespace(returncode=2))
        with self.assertRaises(ScanBlocked):
            scan(b"synthetic fixture", ".txt")
        scan = DefenderScanner(command=lambda: None)
        with self.assertRaises(ScanUnavailable):
            scan(b"synthetic fixture", ".txt")


@unittest.skipUnless(os.getenv("NOLAN_LIVE_MODEL"), "Set NOLAN_LIVE_MODEL to test local Ollama")
class LiveOllama(unittest.TestCase):
    def test_installed_model_produces_real_stream(self):
        with tempfile.TemporaryDirectory() as path:
            client = local_client(create_app(path))
            model = os.environ["NOLAN_LIVE_MODEL"]
            self.assertIn(model,client.get("/api/models").json()["models"])
            r = client.post("/api/chat", json={"model":model,"messages":[{"role":"user","content":"Reply with exactly: LOCAL_OK"}]})
            self.assertEqual(r.status_code,200)
            chunks = list(map(json.loads,r.text.splitlines()))
            self.assertEqual(chunks[-1],{"done":True,"model":model})
            self.assertIn("LOCAL_OK", "".join(x.get("token","") for x in chunks).upper())
