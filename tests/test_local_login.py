"""Local login and persistent redacted audit verification."""
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from assistant_app.audit import AuditLog
from assistant_app.local_auth import COOKIE, IDLE_SECONDS, LocalAuth, password_hash
from assistant_app.server import create_app

ORIGIN = "http://127.0.0.1"
DEMO = {"username":"test","password":"test"}  # Disposable fixture, not an application default.
OWNER = {"username":"workspace-owner","password":"local example passphrase 26"}


def client_for(directory):
    return TestClient(create_app(directory), base_url=ORIGIN)


def headers(client):
    return {"X-Local-Request":client.get("/api/session").json()["token"]}


class LoginTests(unittest.TestCase):
    def test_demo_fixture_login(self):
        # Provision the requested demo password only in a fresh scratch database.
        with tempfile.TemporaryDirectory() as tmp, client_for(tmp) as client:
            csrf = headers(client)
            self.assertTrue(client.get("/api/session").json()["setup_required"])
            self.assertEqual(client.post("/api/login/setup", headers=csrf, json=DEMO).status_code,422)
            self.assertEqual(client.post("/api/login/unlock", headers=csrf, json=DEMO).status_code,409)
            auth = LocalAuth(Path(tmp,"login.sqlite3"))
            salt = os.urandom(16)
            with closing(auth.connect()) as conn, conn:
                conn.execute("INSERT INTO owner VALUES (1, ?, ?, ?)",("test",salt,password_hash("test",salt)))
            self.assertIn("Workspace locked", client.get("/").text)
            self.assertEqual(client.get("/api/history",headers=csrf).status_code,401)
            self.assertEqual(client.post("/api/login/unlock",headers=csrf,json=DEMO).status_code,200)
            self.assertEqual(client.get("/api/history",headers=csrf).status_code,200)
            self.assertEqual(client.post("/api/login/lock",headers=csrf,content=b"").status_code,200)
            self.assertEqual(client.get("/api/history",headers=csrf).status_code,401)

    def test_setup_unlock_restart_logout_and_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            with client_for(tmp) as client:
                csrf = headers(client)
                for url in ("/api/history","/api/memory","/api/audit","/api/models","/api/diagnostics"):
                    self.assertEqual(client.get(url,headers=csrf).status_code,401,url)
                self.assertEqual(client.post("/api/login/setup",json=OWNER,
                                 headers={**csrf,"Origin":"https://other.invalid"}).status_code,403)
                self.assertEqual(client.post("/api/login/setup",json=OWNER).status_code,403)
                result = client.post("/api/login/setup",headers=csrf,json=OWNER)
                self.assertEqual(result.status_code,200,result.text)
                cookie = result.headers["set-cookie"]
                self.assertIn("HttpOnly",cookie)
                self.assertIn("SameSite=strict",cookie)
                self.assertNotIn("Domain=",cookie)
                self.assertEqual(client.post("/api/login/setup",headers=csrf,json=OWNER).status_code,409)
                saved = client.post("/api/memory",headers=csrf,json={"title":"sensitive title","body":"synthetic confidential note"})
                self.assertEqual(saved.status_code,201,saved.text)
                previous = client.cookies[COOKIE]
            with client_for(tmp) as next_client:
                next_client.cookies.set(COOKIE,previous)
                csrf = headers(next_client)
                self.assertFalse(next_client.get("/api/session").json()["setup_required"])
                self.assertEqual(next_client.get("/api/memory",headers=csrf).status_code,401)
                failure = next_client.post("/api/login/unlock",headers=csrf,json={**OWNER,"password":"wrong and secret"})
                self.assertEqual(failure.status_code,401)
                self.assertNotIn("wrong and secret",failure.text)
                next_client.cookies.clear()
                self.assertEqual(next_client.post("/api/login/unlock",headers=csrf,json=OWNER).status_code,200)
                self.assertIn("sensitive title",next_client.get("/api/memory",headers=csrf).text)
                events = next_client.get("/api/audit",headers=csrf).json()["events"]
                self.assertTrue(any(e["action"]=="login_attempt" and e["status"]==401 for e in events))
                self.assertTrue(any(e["action"]=="note_save" and e["status"]==201 for e in events))
                old_cookie = next_client.cookies[COOKIE]
                self.assertEqual(next_client.post("/api/login/lock",headers=csrf,content=b"").status_code,200)
                self.assertEqual(next_client.get("/api/audit",headers={**csrf,"Cookie":f"{COOKIE}={old_cookie}"}).status_code,401)
            log = Path(tmp,"activity.log").read_text(encoding="ascii")
            for secret in (OWNER["username"],OWNER["password"],"wrong and secret","sensitive title","synthetic confidential note",previous):
                self.assertNotIn(secret,log)
            self.assertIn("workspace_locked",log)
            self.assertNotIn(OWNER["password"].encode(),Path(tmp,"login.sqlite3").read_bytes())

    def test_sessions_expire_without_touch_and_old_token_is_replaced(self):
        clock = [0.0]
        auth = LocalAuth(Path("unused"), now=lambda: clock[0])
        first = auth.issue()
        second = auth.issue(first)
        self.assertFalse(auth.check(first))
        clock[0] = IDLE_SECONDS - 1
        self.assertTrue(auth.check(second))
        clock[0] = IDLE_SECONDS
        self.assertFalse(auth.check(second))

    def test_failed_attempts_throttle_and_recover(self):
        from assistant_app.local_auth import AuthError, RETRY_SECONDS
        clock = [0.0]
        with tempfile.TemporaryDirectory() as tmp, patch("assistant_app.local_auth.password_hash",side_effect=lambda value,salt:value.encode()):
            auth = LocalAuth(Path(tmp,"login.sqlite3"),now=lambda:clock[0])
            auth.enter("fixture","strong fixture password",True,None)
            for _ in range(5):
                with self.assertRaises(AuthError) as context:
                    auth.enter("fixture","bad",False,None)
                self.assertEqual(context.exception.status,401)
            with self.assertRaises(AuthError) as context:
                auth.enter("fixture","strong fixture password",False,None)
            self.assertEqual(context.exception.status,429)
            clock[0] += RETRY_SECONDS
            self.assertTrue(auth.check(auth.enter("fixture","strong fixture password",False,None)))

    def test_audit_rotates_keeps_bound_and_does_not_log_unlisted_paths(self):
        with tempfile.TemporaryDirectory() as tmp, patch("assistant_app.audit.MAX_LOG_BYTES",400):
            location = Path(tmp,"activity.log")
            log = AuditLog(location)
            log.record("GET","/secrets/never-write-this",200)
            self.assertFalse(location.exists())
            for n in range(25):
                log.record("POST","/api/login/unlock",401)
            files = list(Path(tmp).glob("activity.*"))
            self.assertEqual(len(files),3)
            self.assertTrue(all(file.stat().st_size<=400 for file in files))
            self.assertTrue(0<len(log.recent()["events"])<25)
