"""Per-user acceleration preferences for the desktop app."""
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

MODES = ("Auto", "Metal GPU", "CPU")


def settings_path():
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif sys.platform == "win32":
        base = Path(os.getenv("APPDATA") or Path.home())
    else:
        base = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "Raw Alchemy" / "acceleration.json"


@dataclass(frozen=True)
class AccelerationSettings:
    mode: str = "Auto"
    preview: bool = True
    export: bool = True

    @property
    def preview_mode(self):
        return self.mode if self.preview else "CPU"

    @property
    def export_mode(self):
        return self.mode if self.export else "CPU"

    @classmethod
    def load(cls):
        try:
            data = json.loads(settings_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        return cls(
            mode=data.get("mode") if data.get("mode") in MODES else "Auto",
            preview=data.get("preview") if isinstance(data.get("preview"), bool) else True,
            export=data.get("export") if isinstance(data.get("export"), bool) else True,
        )

    def save(self):
        path = settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
        try:
            with tmp:
                json.dump(asdict(self), tmp, indent=2)
            Path(tmp.name).replace(path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
