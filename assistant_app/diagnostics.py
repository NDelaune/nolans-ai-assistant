"""Local, bounded diagnostics. This module never accepts user content."""
from collections import deque
from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4

ACTIONS = {
    "sql": "Check the SQLite snapshot, query, and local model if used.",
    "models": "Open Ollama, then refresh the model list.",
    "chat": "Confirm the local model is available, then try again.",
    "spreadsheet": "Check the file format, sheet, header row, and range, then try again.",
    "history": "Check write access and free disk space for local history.",
    "attachment": "Check the selected file and the antivirus status in Windows Security.",
    "memory": "Check free disk space and access to the local memory database."
}
EVENT_CODES = frozenset({
    "OLLAMA_UNAVAILABLE", "MODEL_NOT_AVAILABLE", "REPLY_ALREADY_RUNNING",
    "OLLAMA_GENERATION_FAILED", "CHAT_STREAM_INCOMPLETE", "OLLAMA_STREAM_LOST",
    "SPREADSHEET_INVALID", "HISTORY_ERROR", "HISTORY_CONFLICT", "REQUEST_TOO_LARGE",
    "INVALID_REQUEST", "LOCAL_INTERNAL_ERROR", "ATTACHMENT_BLOCKED", "FILE_SCAN_UNAVAILABLE",
})


class Diagnostics:
    def __init__(self, limit=40):
        self.events = deque(maxlen=limit)
        self.lock = Lock()

    def add(self, operation, code, status):
        if operation not in ACTIONS or code not in EVENT_CODES:
            raise ValueError("Only predefined diagnostic codes are allowed.")
        event = {
            "id": uuid4().hex[:12],
            "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "operation": operation,
            "code": code,
            "status": status,
            "next_step": ("Keep any unsaved work, then reload saved history."
                          if code == "HISTORY_CONFLICT" else ACTIONS[operation]),
        }
        with self.lock:
            self.events.appendleft(event)
        return event["id"]

    def snapshot(self):
        with self.lock:
            return {"scope": "This launcher session; no prompts, file names, or workbook cells.", "events": list(self.events)}

    def clear(self):
        with self.lock:
            self.events.clear()
