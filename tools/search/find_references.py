import threading
from pathlib import Path

from .._symbols import inspectSource

NAME: str = "find_references"
DESCRIPTION: str = "Find syntactic identifier uses by simple name in Python or Java. Does not resolve types or aliases."
PARAMETERS: dict = {
	"path": ("string", "Absolute file or directory path"),
	"symbol": ("string", "Simple identifier"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return inspectSource(NAME, path, args, stop)
