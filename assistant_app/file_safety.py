"""Scan only an uploaded temporary copy, never a user-supplied filesystem path."""
import hashlib
import os
import re
import subprocess
import tempfile
import time
from collections import OrderedDict
from pathlib import Path, PurePath
from threading import Lock

from .sql_analyzer import SUFFIXES as SQLITE_SUFFIXES


class ScanBlocked(Exception):
    """Defender did not return a clean verdict."""


class ScanUnavailable(Exception):
    """The required scanner could not complete."""


def checked_suffix(data, name, allowed):
    suffix = PurePath(name).suffix.casefold()
    if suffix not in allowed:
        raise ValueError("This attachment type is blocked. Select only formats the assistant supports.")
    if data.startswith(b"MZ"):
        raise ValueError("This file looks like a Windows executable. The assistant will not open it.")
    if suffix == ".xlsx":
        if not data.startswith(b"PK\x03\x04"):
            raise ValueError("This is not a valid .xlsx file.")
    elif suffix in SQLITE_SUFFIXES:
        if not data.startswith(b"SQLite format 3\0"):
            raise ValueError("This is not a valid SQLite snapshot.")
    elif data.startswith((b"PK\x03\x04", b"\x7fELF", b"%PDF", b"\xd0\xcf\x11\xe0")) or b"\0" in data:
        raise ValueError("This file is not plain text. The assistant will not open it.")
    return suffix


def defender_command():
    if os.name != "nt":
        return None
    programdata = Path(os.environ.get("ProgramData", r"C:\ProgramData"))
    programfiles = Path(os.environ.get("ProgramW6432", os.environ.get("ProgramFiles", r"C:\Program Files")))
    platform = programdata / "Microsoft" / "Windows Defender" / "Platform"
    try:
        versions = sorted(
            (p for p in platform.iterdir() if re.fullmatch(r"\d+(?:\.\d+)+(?:-\d+)?", p.name)),
            key=lambda p: tuple(int(v) for v in re.split(r"[.-]", p.name)),
            reverse=True,
        )
    except OSError:
        versions = []
    candidates = [(p / "MpCmdRun.exe", platform) for p in versions]
    fallback = programfiles / "Windows Defender"
    candidates.append((fallback / "MpCmdRun.exe", fallback))
    for candidate, trusted in candidates:
        try:
            path = candidate.resolve(strict=True)
            if path.is_file() and path.is_relative_to(trusted.resolve(strict=True)):
                return path
        except OSError:
            continue
    return None


class DefenderScanner:
    def __init__(self, command=defender_command, run=subprocess.run):
        self.resolve_command = command
        self.run = run
        self.lock = Lock()
        self.recent = OrderedDict()

    def __call__(self, data, suffix):
        if suffix not in {".xlsx", ".csv", ".txt", ".md"} | SQLITE_SUFFIXES:
            raise ScanBlocked("Unsupported attachment type.")
        digest = hashlib.sha256(data).digest()
        key = (digest, suffix)
        if not self.lock.acquire(blocking=False):
            raise ScanUnavailable("A file scan is already running. Wait a moment and try again.")
        try:
            now = time.monotonic()
            if self.recent.get(key, 0) > now:
                return
            try:
                command = self.resolve_command()
                if not command:
                    raise ScanUnavailable("Microsoft Defender could not be found. File analysis requires Defender on Windows.")
                with tempfile.TemporaryDirectory(prefix="nolan-attachment-") as folder:
                    sample = Path(folder) / ("attachment" + suffix)
                    sample.write_bytes(data)
                    result = self.run(
                        [str(command), "-Scan", "-ScanType", "3", "-File", str(sample), "-DisableRemediation"],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=40, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    if result.returncode != 0 or not sample.is_file() or hashlib.sha256(sample.read_bytes()).digest() != digest:
                        raise ScanBlocked("Defender did not return a clean result. The file was not opened.")
            except subprocess.TimeoutExpired as exc:
                raise ScanUnavailable("Defender did not finish in time. The file was not opened.") from exc
            except OSError as exc:
                if getattr(exc, "winerror", None) in {225, 226}:
                    raise ScanBlocked("Windows blocked this attachment. The file was not opened.") from exc
                raise ScanUnavailable("Defender could not scan this file. Check Windows Security and try again.") from exc
            self.recent[key] = time.monotonic() + 45
            self.recent.move_to_end(key)
            while len(self.recent) > 16:
                self.recent.popitem(last=False)
        finally:
            self.lock.release()
