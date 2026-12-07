"""Regression tests for Windows dependency upgrades."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import venv


ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(sys.platform == "win32", "Windows launcher")
class WindowsLauncherTests(unittest.TestCase):
    def test_launch_skip_upgrade_and_failed_install(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("start.cmd", "launcher_dependencies.py"):
                shutil.copyfile(ROOT / name, root / name)
            venv.EnvBuilder(with_pip=True).create(root / ".venv")
            marker = root / ".venv" / "assistant-deps.ready"
            marker.write_bytes(b"")  # Previous release's marker.
            (root / "assistant_app.py").write_text("print('APP_STARTED')", encoding="utf-8")
            requirements = root / "requirements.txt"

            def run():
                return subprocess.run(["cmd.exe", "/d", "/c", "start.cmd"], cwd=root,
                                      capture_output=True, text=True, timeout=90)

            def check(marker_changes, expected):
                result = run()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("APP_STARTED", result.stdout)
                self.assertEqual("Installing dependencies" in result.stdout, marker_changes)
                self.assertEqual(marker.read_text(encoding="ascii").strip(),
                                 hashlib.sha256(expected).hexdigest())

            initial = b"--no-index\n"
            requirements.write_bytes(initial)
            check(True, initial)
            check(False, initial)
            updated = b"--no-index\n# updated requirements\n"
            requirements.write_bytes(updated)
            check(True, updated)
            check(False, updated)

            requirements.write_bytes(b"--no-index\nlauncher-test-nonexistent-requirement==0.0.1\n")
            failure = run()
            self.assertNotEqual(failure.returncode, 0)
            self.assertNotIn("APP_STARTED", failure.stdout)
            self.assertFalse(marker.exists())
            requirements.write_bytes(updated)
            check(True, updated)
