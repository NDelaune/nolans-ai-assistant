"""Keep the Windows launcher's project-local dependencies in sync."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parent


def sync_dependencies(root):
    requirements = root / "requirements.txt"
    marker = root / ".venv" / "assistant-deps.ready"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    if marker.exists() and marker.read_bytes().strip() == digest.encode("ascii"):
        return

    # An old marker is not valid after a failed or interrupted upgrade, even
    # if the user restores the previous requirements file before restarting.
    marker.unlink(missing_ok=True)
    print("Installing dependencies into this project's virtual environment...", flush=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(requirements)],
                   cwd=root, check=True)
    if hashlib.sha256(requirements.read_bytes()).hexdigest() != digest:
        raise OSError("requirements.txt changed during installation. Restart to try again.")

    with NamedTemporaryFile(dir=marker.parent, prefix="assistant-deps-", delete=False) as temp:
        pending = Path(temp.name)
        try:
            temp.write((digest + "\n").encode("ascii"))
            temp.close()
            os.replace(pending, marker)
        finally:
            temp.close()
            pending.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        sync_dependencies(ROOT)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Could not update the project's dependencies: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
