import threading
from pathlib import Path
from ._history import capture, files, save

NAME: str = "create_snapshot"
DESCRIPTION: str = "Save a file or project tree locally in this chat. Return a snapshot ID. Limit 64 MiB, 5000 files."
PARAMETERS: dict = {
	"path": ("string", "Absolute file or directory"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	key: str = save(capture(files(path, stop)), args.get("_session", ""), path)
	return f"Snapshot {key}"
