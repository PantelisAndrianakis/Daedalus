import threading
from pathlib import Path

from .._symbols import inspectSource

NAME: str = "project_map"
DESCRIPTION: str = "Summarize Python and Java files with their top-level declarations."
PARAMETERS: dict = {
	"path": ("string", "Absolute file or directory path"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return inspectSource(NAME, path, args, stop)
