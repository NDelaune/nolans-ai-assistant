"""Run with Playwright installed and Edge available. Uses only generated fixtures."""
import hashlib
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

from examples.make_sample_sqlite import create as make_sqlite
from .login_helpers import unlock_browser
from .workspace_helpers import go
from .test_assistant import fixture

ROOT = Path(__file__).resolve().parent.parent


def main():
    with tempfile.TemporaryDirectory() as temp:
        xlsx = Path(temp) / "expenses.xlsx"
        xlsx.write_bytes(fixture())
        digest = hashlib.sha256(xlsx.read_bytes()).digest()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        env = {**os.environ,"NOLAN_PORT":str(port),"NOLAN_DATA_DIR":temp,"NOLAN_NO_BROWSER":"1"}
        command = ["cmd.exe","/d","/c","start.cmd"]
        log = open(Path(temp) / "app.log","w+")
        proc = subprocess.Popen(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            for _ in range(160):
                try:
                    if httpx.get(base + "/api/health", timeout=.5, trust_env=False).json()["ready"]:
                        break
                except (httpx.HTTPError, ValueError, KeyError):
                    pass
                if proc.poll() is not None:
                    log.seek(0)
                    raise AssertionError(log.read())
                time.sleep(.25)
            else:
                raise AssertionError("Windows launcher did not become ready.")
            with sync_playwright() as p:
                browser = p.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(accept_downloads=True)
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.goto(base)
                unlock_browser(page, expect, setup=True)
                expect(page.get_by_role("heading",name="Nolan's AI Assistant")).to_be_visible()
                expect(page.locator("#connection")).to_contain_text("Ollama connected",timeout=12000)
                expect(page.locator("#model")).to_have_value("qwen3.8:27b")
                expect(page.locator("#dash-model")).to_have_text("qwen3.8:27b")
                assert int(page.locator("#dash-models").inner_text()) >= 1
                expect(page.locator("#dash-chats")).to_have_text("0")
                expect(page.locator("#dash-total")).to_have_text("No report yet")
                go(page, expect, "spreadsheets")
                page.locator("#file").set_input_files(str(xlsx))
                expect(page.locator("#sheet")).to_contain_text("Expenses")
                expect(page.locator("#file-status")).to_contain_text("Microsoft Defender found no threats")
                go(page, expect, "references")
                page.locator("#docs").set_input_files({"name":"example.md","mimeType":"text/markdown","buffer":b"# Harmless reference"})
                expect(page.locator("#doc-status")).to_contain_text("1 reference file(s) passed the Defender check.")
                go(page, expect, "spreadsheets")
                page.locator("#sheet").select_option("Expenses")
                page.locator("#preview").click()
                expect(page.locator("#preview-data")).to_contain_text("Expenses!A1:D6")
                page.locator("#group").select_option("Category")
                page.locator("#duplicate-key").select_option("ID")
                page.locator("#duplicates").select_option("first")
                page.locator("#date-column").select_option("Date")
                page.locator("#start").fill("2026-12-01")
                page.locator("#end").fill("2026-12-31")
                page.get_by_role("button",name="Analyze worksheet").click()
                expect(page.locator("#results")).to_contain_text("Total: 0.30")
                expect(page.locator("#results")).to_contain_text("2 of 5 data rows")
                expect(page.locator("#dash-total")).to_have_text("0.30")
                expect(page.locator("#dash-report-note")).to_contain_text("Expenses!A1:D6")
                page.once("dialog",lambda d:d.dismiss())
                page.locator("#export").click()
                expect(page.locator("#export")).to_be_enabled()
                page.once("dialog",lambda d:d.accept())
                with page.expect_download() as event:
                    page.locator("#export").click()
                report = event.value
                assert report.suggested_filename == "workbook-report.json"
                assert '"total": "0.30"' in report.path().read_text(encoding="utf-8")
                expect(page.locator("#export")).to_be_disabled()
                assert hashlib.sha256(xlsx.read_bytes()).digest() == digest

                go(page, expect, "chat")
                page.locator("#message").fill("unfinished synthetic chat draft")
                go(page, expect, "memory")
                page.locator("#note-title").fill("LanternDesk release")
                page.locator("#note-body").fill("The LanternDesk release verification code is LANTERN_OK.")
                page.reload()
                expect(page.locator("#message")).to_have_value("unfinished synthetic chat draft")
                expect(page.locator("#note-title")).to_have_value("LanternDesk release")
                expect(page.locator("#note-body")).to_have_value("The LanternDesk release verification code is LANTERN_OK.")
                expect(page.locator("#dash-total")).to_have_text("0.30")
                expect(page.locator("#file-status")).to_contain_text("Recovered the last saved report")
                page.locator("#memory-save").click()
                expect(page.locator("#memory-list")).to_contain_text("LanternDesk release")
                go(page, expect, "chat")
                page.locator("#message").fill("What is the LanternDesk release verification code? Reply with only the code.")
                page.locator("#send").click()
                expect(page.locator("#chat-status")).to_contain_text("Reply complete",timeout=120000)
                expect(page.locator("#memory-sources summary")).to_have_text("Saved notes matched: 1")
                expect(page.locator(".message.assistant")).to_contain_text("LANTERN_OK")
                go(page, expect, "memory")
                page.locator("#memory-list summary").click()
                page.once("dialog",lambda d:d.accept())
                page.get_by_role("button",name="Forget note").click()
                expect(page.locator("#memory-status")).to_have_text("No saved notes yet.")
                go(page, expect, "chat")
                page.once("dialog",lambda d:d.accept())
                page.locator("#delete").click()
                expect(page.locator("#dash-chats")).to_have_text("0")

                page.locator("#message").fill("Reply with exactly: BROWSER_OK")
                page.locator("#send").click()
                expect(page.locator("#chat-status")).to_contain_text("Reply complete",timeout=120000)
                expect(page.locator(".message.assistant")).to_contain_text("BROWSER_OK")
                expect(page.locator("#dash-chats")).to_have_text("1")
                page.reload()
                expect(page.locator(".message.assistant")).to_contain_text("BROWSER_OK")
                expect(page.locator("#dash-chats")).to_have_text("1")
                page.locator("#new").click()
                # Keep the cancellation fixture in the browser: unroute() can
                # otherwise release a parked request to the real Ollama server.
                page.evaluate("""() => {
                    const fetchOriginal = window.fetch;
                    window.fetch = (url, options) => {
                        if (url === "/api/chat" && JSON.parse(options.body).memory_query === "Cancel this request") {
                            return new Promise((_, reject) => {
                                if (options.signal.aborted) reject(new DOMException("Stopped", "AbortError"));
                                else options.signal.addEventListener("abort", () => reject(new DOMException("Stopped", "AbortError")), {once:true});
                            });
                        }
                        return fetchOriginal(url, options);
                    };
                }""")
                page.locator("#message").fill("Cancel this request")
                page.locator("#send").click()
                expect(page.locator("#stop")).to_be_enabled()
                page.locator("#stop").click()
                expect(page.locator("#chat-status")).to_contain_text("Stopped")
                expect(page.locator("#message")).to_have_value("Cancel this request")
                page.locator("#history").select_option(label="Reply with exactly: BROWSER_OK")
                page.once("dialog",lambda d:d.accept())
                page.locator("#delete").click()
                expect(page.locator(".message.assistant")).to_have_count(0)
                page.reload()
                expect(page.locator(".message.assistant")).to_have_count(0)
                page.locator("#private-mode").check()
                expect(page.locator("#history")).to_be_disabled()
                expect(page.locator("#use-memory")).to_be_disabled()
                go(page, expect, "memory")
                expect(page.locator("#memory-panel")).to_be_hidden()
                expect(page.locator("#memory-private-notice")).to_be_visible()
                go(page, expect, "chat")
                page.locator("#message").fill("Reply with exactly: PRIVATE_OK")
                page.locator("#send").click()
                expect(page.locator("#chat-status")).to_contain_text("Not saved",timeout=120000)
                expect(page.locator(".message.assistant")).to_contain_text("PRIVATE_OK")
                expect(page.locator("#dash-chats")).to_have_text("0")
                page.locator("#message").fill("private draft must not return")
                page.reload()
                expect(page.locator("#message")).not_to_have_value("private draft must not return")
                expect(page.locator("#dash-chats")).to_have_text("0")
                expect(page.locator(".message.assistant")).to_have_count(0)
                go(page, expect, "sql")
                sql_fixture = Path(temp, "browser-sales.sqlite3")
                make_sqlite(sql_fixture)
                sql_original = sql_fixture.read_bytes()
                page.locator("#sql-file").set_input_files(str(sql_fixture))
                expect(page.locator("#sql-status")).to_contain_text("Backup ready", timeout=20000)
                page.locator("#sql-request").fill(
                    "Use sales. List region first and the sum of amount_cents second as total_cents. "
                    "Group by region and sort by total_cents descending. Include all months."
                )
                page.locator("#sql-draft").click()
                expect(page.locator("#sql-status")).to_contain_text("Draft ready",timeout=80000)
                expect(page.locator("#sql-results tr")).to_have_count(0)
                page.locator("#sql-run").click()
                expect(page.locator("#sql-status")).to_contain_text("2 row(s) shown.",timeout=20000)
                expect(page.locator("#sql-results tbody tr").nth(0)).to_have_text("West5000")
                expect(page.locator("#sql-results tbody tr").nth(1)).to_have_text("East4000")
                assert sql_fixture.read_bytes() == sql_original
                page.once("dialog",lambda d:d.accept())
                page.locator("#sql-clear").click()
                expect(page.locator("#sql-results tr")).to_have_count(0)

                expect(page.locator("#diagnostics-status")).to_contain_text("No errors recorded")
                go(page, expect, "spreadsheets")
                page.locator("#file").set_input_files({"name":"private-demo.xlsx","mimeType":"application/octet-stream","buffer":b"not an xlsx"})
                expect(page.locator("#file-status")).to_contain_text("Incident:")
                go(page, expect, "diagnostics")
                expect(page.locator("#diagnostics-list")).to_contain_text("SPREADSHEET_INVALID")
                page.once("dialog",lambda d:d.accept())
                with page.expect_download() as incident:
                    page.locator("#download-errors").click()
                diag = incident.value.path().read_text(encoding="utf-8")
                assert "SPREADSHEET_INVALID" in diag and "private-demo.xlsx" not in diag
                page.once("dialog",lambda d:d.accept())
                page.locator("#clear-errors").click()
                expect(page.locator("#diagnostics-status")).to_contain_text("No errors recorded")
                page.set_viewport_size({"width":390,"height":850})
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert not errors, errors
                browser.close()
                print("Windows Edge smoke passed: launcher, live Qwen chat and history, stop, Excel, SQLite drafting and query execution, confirmed export, mobile layout.")
        finally:
            subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],capture_output=True,check=False)
            proc.wait(timeout=10)
            log.close()


if __name__ == "__main__":
    main()
