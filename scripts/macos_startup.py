"""PyInstaller runtime hook. Run before Tk, NumPy or the GUI are imported."""
import faulthandler
import os
import sys
import time
from pathlib import Path


def _start_logging():
    path = Path.home() / "Library" / "Logs" / "RawAlchemy" / "RawAlchemy.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size >= 2 * 1024 * 1024:
        path.replace(path.with_suffix(".log.1"))

    # Finder provides no terminal. Capture native diagnostics as well as Python
    # tracebacks. Keep the file open for faulthandler until interpreter shutdown.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    stream = os.fdopen(fd, "a", encoding="utf-8", errors="backslashreplace", buffering=1)
    os.dup2(fd, 1)
    os.dup2(fd, 2)
    sys.stdout = sys.stderr = stream
    faulthandler.enable(stream)
    print(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] RawAlchemy starting "
          f"pid={os.getpid()} arch={os.uname().machine} python={sys.version.split()[0]}")


try:
    _start_logging()
except (OSError, RuntimeError) as exc:
    # A read-only home directory must not prevent the app from opening.
    print(f"RawAlchemy startup log unavailable: {exc}", file=sys.stderr)
