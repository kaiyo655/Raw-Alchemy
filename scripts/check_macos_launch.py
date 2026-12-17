"""Launch a copy of the built .app outside the source tree and verify Tk mapped."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def check_launch(bundle):
    executable = bundle.resolve() / "Contents" / "MacOS" / "RawAlchemy"
    with TemporaryDirectory() as home:
        log = Path(home) / "Library" / "Logs" / "RawAlchemy" / "RawAlchemy.log"
        env = dict(os.environ, HOME=home)
        for key in ("PYTHONPATH", "PYTHONHOME", "DYLD_LIBRARY_PATH", "DYLD_FRAMEWORK_PATH"):
            env.pop(key, None)
        try:
            result = subprocess.run(
                [str(executable), "--smoke-test"], cwd="/", env=env, timeout=120,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout or b""
            status = "timed out"
        else:
            output = result.stdout
            status = result.returncode
        text = log.read_text(errors="replace") if log.exists() else ""
        if status != 0 or "RawAlchemy main window ready" not in text:
            print(output.decode(errors="replace"), file=sys.stderr)
            print(text, file=sys.stderr)
            raise SystemExit(f"Packaged GUI failed to start ({status})")
        print("Packaged GUI opened and logged its startup.")


if __name__ == "__main__":
    check_launch(Path(sys.argv[1]))
