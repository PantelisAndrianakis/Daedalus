import threading
from pathlib import Path

NAME: str = "glob_files"
DESCRIPTION: str = "Find files recursively by relative glob, including **/*.java."
PARAMETERS: dict = {
	"path": ("string", "Absolute directory"),
	"pattern": ("string", "Glob relative to directory"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from .._walk import matches
	return matches(path, args["pattern"], stop)
