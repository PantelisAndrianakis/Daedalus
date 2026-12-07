import threading
from pathlib import Path

from .._symbols import inspectSource

NAME: str = "file_outline"
DESCRIPTION: str = "List Python or Java declarations and their line ranges."
PARAMETERS: dict = {
	"path": ("string", "Absolute file path"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return inspectSource(NAME, path, args, stop)
