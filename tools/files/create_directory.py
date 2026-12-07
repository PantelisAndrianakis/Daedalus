import threading
from pathlib import Path

NAME: str = "create_directory"
DESCRIPTION: str = "Create a directory and missing parents."
PARAMETERS: dict = {
	"path": ("string", "Absolute directory"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	path.mkdir(parents=True, exist_ok=True)
	return f"Directory ready: {path}"
