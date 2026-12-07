"""Single-owner localhost login. This is an app lock, not file encryption."""
import hashlib
import secrets
import sqlite3
import threading
import time
from contextlib import closing

COOKIE = "nolan_local_login"
IDLE_SECONDS = 20 * 60
MAX_SESSION_SECONDS = 12 * 60 * 60
RETRY_SECONDS = 30


def password_hash(value, salt):
    # OWASP scrypt configuration; the password itself is never written to disk.
    return hashlib.scrypt(value.encode("utf-8"), salt=salt, n=2**17, r=8, p=1,
                          maxmem=160 * 1024 * 1024, dklen=32)


class AuthError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class LocalAuth:
    def __init__(self, path, now=time.monotonic):
        self.path = path
        self.now = now
        self.sessions = {}
        self.guard = threading.Lock()
        self.credentials = threading.Lock()
        self.failures = 0
        self.retry_after = 0.0

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=5)
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS owner (id INTEGER PRIMARY KEY CHECK(id=1), "
                         "username TEXT NOT NULL, salt BLOB NOT NULL, verifier BLOB NOT NULL)")
            return conn
        except Exception:
            conn.close()
            raise

    def read(self):
        with closing(self.connect()) as conn:
            return conn.execute("SELECT username, salt, verifier FROM owner WHERE id=1").fetchone()

    def configured(self):
        return self.read() is not None

    def check(self, token, touch=False):
        if not token or len(token) > 80:
            return False
        now = self.now()
        with self.guard:
            current = self.sessions.get(token)
            if current is None:
                return False
            born, used = current
            if now - born >= MAX_SESSION_SECONDS or now - used >= IDLE_SECONDS:
                self.sessions.pop(token, None)
                return False
            if touch:
                self.sessions[token] = (born, now)
            return True

    def issue(self, old_token=None):
        token = secrets.token_urlsafe(32)
        now = self.now()
        with self.guard:
            self.sessions.pop(old_token, None)
            inactive = [key for key,(created,used) in self.sessions.items()
                        if now - created >= MAX_SESSION_SECONDS or now - used >= IDLE_SECONDS]
            for key in inactive:
                self.sessions.pop(key, None)
            if len(self.sessions) >= 8:
                self.sessions.pop(min(self.sessions, key=lambda key: self.sessions[key][1]))
            self.sessions[token] = (now, now)
        return token

    def lock(self, token):
        with self.guard:
            self.sessions.pop(token, None)

    def enter(self, username, password, enrolling, cookie):
        if not self.credentials.acquire(blocking=False):
            raise AuthError(429, "Another login is being checked. Try again in a moment.")
        try:
            if self.now() < self.retry_after:
                raise AuthError(429, "Too many incorrect attempts. Wait 30 seconds and try again.")
            row = self.read()
            if enrolling:
                if row:
                    raise AuthError(409, "A login already exists. Reload and sign in.")
                salt = secrets.token_bytes(16)
                digest = password_hash(password, salt)
                with closing(self.connect()) as conn, conn:
                    cursor = conn.execute("INSERT OR IGNORE INTO owner VALUES (1, ?, ?, ?)", (username,salt,digest))
                    if cursor.rowcount != 1:
                        raise AuthError(409, "A login already exists. Reload and sign in.")
            else:
                if not row:
                    raise AuthError(409, "Create a login for this workspace first.")
                name, salt, expected = row
                match = secrets.compare_digest(expected, password_hash(password, salt))
                if not match or not secrets.compare_digest(name.encode(), username.encode()):
                    self.failures += 1
                    if self.failures >= 5:
                        self.failures = 0
                        self.retry_after = self.now() + RETRY_SECONDS
                    raise AuthError(401, "Incorrect username or password.")
            self.failures = 0
            self.retry_after = 0
            return self.issue(cookie)
        finally:
            self.credentials.release()
