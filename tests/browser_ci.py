"""Headless end-to-end regression against the real UI/API with synthetic data and a fake Ollama."""
import json
import os
import queue
import socket
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

from assistant_app.server import create_app
from examples.make_sample_sqlite import create as create_sales
from .login_helpers import unlock_browser
from .workspace_helpers import go


def main():
    requests, drafts = queue.Queue(), queue.Queue()
    executed = []

    def fake_ollama(request):
        if request.method == "GET" and request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "fixture:local"}]})
        assert request.method == "POST" and request.url.path == "/api/chat"
        payload = json.loads(request.content)
        if not payload["stream"]:
            drafts.put(payload)
            sql = "SELECT region, SUM(amount_cents) AS total_cents FROM sales GROUP BY region ORDER BY total_cents DESC"
            return httpx.Response(200, json={"message": {"content": json.dumps({"sql": sql})}})
        requests.put(payload)
        return httpx.Response(200, text='{"message":{"content":"BROWSER_OK [M1]"},"done":false}\n{"done":true}\n')

    with tempfile.TemporaryDirectory() as temp, socket.socket() as listener:
        # The synthetic attachment alone uses a scanner stub. Windows live smoke still exercises Defender.
        app = create_app(temp, transport=httpx.MockTransport(fake_ollama), scanner=lambda *_: None)
        listener.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 12
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            assert server.started, "Test app did not start"
            with sync_playwright() as p:
                channel = os.getenv("NOLAN_TEST_BROWSER")
                browser = p.chromium.launch(**({"channel": channel} if channel else {}))
                context = browser.new_context()
                page = context.new_page()
                stale = context.new_page()
                errors = []
                for tab in (page, stale):
                    tab.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(base)
                unlock_browser(page, expect, setup=True)
                stale.goto(base)
                home = page.get_by_role("navigation", name="Choose a tool")
                expect(home.get_by_role("link")).to_have_count(7)
                assert len(set(home.locator(".tool-icon").evaluate_all(
                    "(icons) => icons.map(icon => getComputedStyle(icon).backgroundColor)"
                ))) == 7
                home.locator('a[href="#chat"]').click()
                expect(page.locator('[data-nav="chat"]')).to_have_attribute("aria-current","page")
                page.locator("#message").fill("Keep this draft when switching pages")
                go(page, expect, "references")
                mock_source = {"name":"source.md","mimeType":"text/markdown","buffer":b"reference fixture"}
                page.locator("#docs").set_input_files(mock_source)
                expect(page.locator("#doc-status")).to_contain_text("1 reference file(s)")
                page.go_back()
                expect(page.locator("#message")).to_be_visible()
                expect(page.locator("#message")).to_have_value("Keep this draft when switching pages")
                expect(page.locator("#include-docs")).to_be_enabled()
                page.go_forward()
                expect(page.locator("#doc-status")).to_be_visible()
                go(stale, expect, "chat")
                for tab in (page, stale):
                    expect(tab.locator("#model")).to_have_value("fixture:local")
                    expect(tab.locator("#dash-chats")).to_have_text("0")

                go(page, expect, "memory")
                page.locator("#note-title").fill("Ledger verification")
                page.locator("#note-body").fill("Ledger verification note for the test.")
                page.locator("#memory-save").click()
                expect(page.locator("#memory-status")).to_have_text("1 saved note(s).")

                go(page, expect, "spreadsheets")
                fixture = ["ID,Date,Category,Amount",
                           "old,2025-12-01,Outside,200",
                           "bad,not-a-date,Invalid,100",
                           "G0,2026-12-01,Duplicate,999",
                           *(f"G{i},2026-12-02,Category {i},1" for i in range(11))]
                page.locator("#file").set_input_files({"name": "ledger.csv", "mimeType": "text/csv",
                                                      "buffer": ("\n".join(fixture) + "\n").encode()})
                expect(page.locator("#preview")).to_be_enabled()
                page.locator("#preview").click()
                page.locator("#date-column").select_option("Date")
                page.locator("#start").fill("2026-12-01")
                page.locator("#end").fill("2026-12-31")
                page.locator("#duplicate-key").select_option("ID")
                page.locator("#duplicates").select_option("last")
                page.locator("#group").select_option("Category")
                page.get_by_role("button", name="Analyze worksheet").click()
                expect(page.locator("#results")).to_contain_text("Total: 11.00")

                go(page, expect, "chat")
                page.locator("#include-report").check()
                page.locator("#message").fill("Explain this ledger verification report")
                with page.expect_response(lambda r: r.url.endswith("/api/history") and r.request.method == "PUT") as saved:
                    page.locator("#send").click()
                assert saved.value.ok
                expect(page.locator(".message.assistant")).to_contain_text("BROWSER_OK")
                payload = requests.get(timeout=5)
                content = payload["messages"][-1]["content"]
                evidence = json.loads(content.split("Verified spreadsheet report: ", 1)[1].split("\n", 1)[0])
                assert evidence["total"] == "11.00" and evidence["rows"] == 11, evidence
                assert evidence["date_column"] == "Date" and evidence["start"] == "2026-12-01", evidence
                assert evidence["end"] == "2026-12-31" and evidence["excluded_by_date"] == evidence["invalid_dates"] == 1, evidence
                assert evidence["duplicate_key"] == "ID" and evidence["duplicate_policy"] == "last", evidence
                assert evidence["duplicates_removed"] == 1 and evidence["groups_omitted"] == 1, evidence
                assert len(evidence["group_totals"]) == 10 and "Ledger verification" in content

                stale.locator("#message").fill("This old tab must not overwrite the first tab")
                with stale.expect_response(lambda r: r.url.endswith("/api/history") and r.request.method == "PUT") as rejected:
                    stale.locator("#send").click()
                assert rejected.value.status == 409
                expect(stale.locator("#reload-history")).to_be_visible()
                expect(stale.locator(".message.assistant")).to_contain_text("BROWSER_OK")
                expect(stale.locator("#message")).to_have_value("This old tab must not overwrite the first tab")
                with stale.expect_download() as recovery:
                    stale.locator("#download-unsaved-history").click()
                recovery_data = json.loads(recovery.value.path().read_text(encoding="utf-8"))
                assert recovery_data["draft"] == "This old tab must not overwrite the first tab"
                assert recovery_data["conversations"][0]["messages"][-1]["content"] == "BROWSER_OK [M1]"
                stale.once("dialog", lambda dialog: dialog.accept())
                stale.locator("#reload-history").click()
                expect(stale.locator("#reload-history")).to_be_hidden()
                expect(stale.locator(".message.user")).to_contain_text("Explain this ledger verification report")
                expect(stale.locator("#message")).to_have_value("This old tab must not overwrite the first tab")

                page.reload()
                expect(page.locator(".message.user")).to_contain_text("Explain this ledger verification report")
                expect(page.locator(".message.assistant")).to_contain_text("BROWSER_OK")
                citations = page.locator(".message.assistant .saved-memory-sources")
                expect(citations).to_have_count(1)
                citations.locator("summary").click()
                expect(citations).to_contain_text("Ledger verification")
                citations.get_by_role("link",name="Ledger verification").click()
                expect(page.locator('[data-page="memory"]')).to_be_visible()
                expect(page.locator("#memory-list pre")).to_be_visible()
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="Forget note").click()
                expect(page.locator("#memory-status")).to_have_text("No saved notes yet.")
                go(page, expect, "chat")
                page.reload()
                citations = page.locator(".message.assistant .saved-memory-sources")
                citations.locator("summary").click()
                expect(citations).to_contain_text("forgotten", ignore_case=True)
                assert "Ledger verification note" not in citations.inner_text()
                go(page, expect, "sql")
                sql_fixture = Path(temp, "ci-sales.sqlite3")
                create_sales(sql_fixture)
                page.locator("#sql-file").set_input_files(str(sql_fixture))
                expect(page.locator("#sql-status")).to_contain_text("Backup ready")
                page.on("request", lambda req: executed.append(req) if "/api/sql/query" in req.url else None)
                page.locator("#sql-request").fill("Show region, then total cents, largest total first")
                go(page, expect, "home")
                go(page, expect, "sql")
                expect(page.locator("#sql-request")).to_have_value("Show region, then total cents, largest total first")
                page.locator("#sql-draft").click()
                expect(page.locator("#sql-status")).to_contain_text("Draft ready")
                expect(page.locator("#sql-results tr")).to_have_count(0)
                assert not executed
                draft = drafts.get(timeout=5)
                context_data = json.loads(draft["messages"][-1]["content"])
                assert context_data["schema"][0]["name"] == "sales"
                assert "2500" not in draft["messages"][-1]["content"]
                page.locator("#sql-run").click()
                expect(page.locator("#sql-results tbody tr").nth(0)).to_have_text("West5000")
                expect(page.locator("#sql-results tbody tr").nth(1)).to_have_text("East4000")
                assert len(executed) == 1
                go(page, expect, "activity")
                page.locator("#audit-refresh").click()
                expect(page.locator("#audit-events")).to_contain_text("sqlite query")
                expect(page.locator("#audit-events")).to_contain_text("login setup")
                page.once("dialog",lambda dialog: dialog.accept())
                page.locator("#lock-workspace").click()
                expect(page.locator("#login-title")).to_have_text("Workspace locked")
                expect(stale.locator("#login-title")).to_have_text("Workspace locked")
                unlock_browser(page, expect)
                page.set_viewport_size({"width":360,"height":720})
                for name in ("home","chat","spreadsheets","sql","references","memory","activity","diagnostics"):
                    go(page, expect, name)
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), name
                go(page, expect, "chat")
                expect(page.locator(".message.assistant")).to_contain_text("BROWSER_OK")
                assert not errors, errors
                browser.close()
                print("Browser checks passed: seven tool pages, home, browser history, mobile layout, draft and result handoff, and login.")
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive(), "Test app did not stop"


if __name__ == "__main__":
    main()
