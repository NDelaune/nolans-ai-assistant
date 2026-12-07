"""Bounded local audit file. Only fixed action labels and status codes are accepted."""
import json
from datetime import datetime, timezone
from threading import Lock

MAX_LOG_BYTES = 512 * 1024
ACTIONS = {
    ("POST", "/api/login/setup"): "login_setup",
    ("POST", "/api/login/unlock"): "login_attempt",
    ("POST", "/api/login/lock"): "workspace_locked",
    ("POST", "/api/chat"): "chat_request",
    ("PUT", "/api/history"): "history_save_request",
    ("POST", "/api/memory"): "note_save",
    ("POST", "/api/files/check"): "reference_check",
    ("POST", "/api/spreadsheet/inspect"): "workbook_preview",
    ("POST", "/api/spreadsheet/report"): "workbook_report",
    ("POST", "/api/sql/schema"): "sqlite_schema",
    ("POST", "/api/sql/query"): "sqlite_query",
    ("POST", "/api/sql/draft"): "sqlite_draft",
    ("DELETE", "/api/diagnostics"): "diagnostics_cleared",
}


class AuditLog:
    def __init__(self, path):
        self.path = path
        self.archives = [path.with_suffix(".log.1"), path.with_suffix(".log.2")]
        self.lock = Lock()
        self.write_failed = False

    def record(self, method, path, status):
        action = ACTIONS.get((method, path))
        if method == "DELETE" and path.startswith("/api/memory/"):
            action = "note_delete"
        if not action:
            return
        entry = {"time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "action": action, "status": status,
                 "result": ("stream_opened" if action == "chat_request" and status < 400
                            else "accepted" if status < 400 else "rejected")}
        line = (json.dumps(entry, separators=(",",":")) + "\n").encode("ascii")
        with self.lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                first, second = self.archives
                if self.path.exists() and self.path.stat().st_size + len(line) > MAX_LOG_BYTES:
                    if first.exists():
                        first.replace(second)
                    self.path.replace(first)
                with self.path.open("ab") as stream:
                    stream.write(line)
            except OSError:
                self.write_failed = True

    def recent(self):
        entries = []
        with self.lock:
            for path in (self.path, *self.archives):
                if not path.exists():
                    continue
                with path.open("rb") as stream:
                    stream.seek(max(0, path.stat().st_size - MAX_LOG_BYTES))
                    lines = stream.read(MAX_LOG_BYTES).splitlines()
                for line in reversed(lines):
                    try:
                        entry = json.loads(line)
                        if (isinstance(entry, dict) and entry.get("action") in {*ACTIONS.values(), "note_delete"}
                                and type(entry.get("status")) is int and 100 <= entry["status"] <= 599
                                and entry.get("result") in {"accepted", "rejected", "stream_opened"}):
                            date = datetime.fromisoformat(entry["time_utc"]).isoformat(timespec="seconds")
                            entries.append({"time_utc": date, "action": entry["action"],
                                            "status": entry["status"], "result": entry["result"]})
                    except (KeyError, ValueError, TypeError, UnicodeError):
                        continue
                    if len(entries) >= 100:
                        break
                if len(entries) >= 100:
                    break
            return {"events": entries, "write_failed": self.write_failed}
