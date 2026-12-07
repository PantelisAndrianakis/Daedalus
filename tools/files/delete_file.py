import threading
from pathlib import Path

NAME: str = "delete_file"
DESCRIPTION: str = "Permanently delete one regular file after confirmation."
PARAMETERS: dict = {
	"path": ("string", "Absolute file path"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	path.unlink()
	snapshots.pop(path, None)
	return f"Deleted {path}"
