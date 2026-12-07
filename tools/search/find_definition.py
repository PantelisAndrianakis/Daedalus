import threading
from pathlib import Path

from .._symbols import inspectSource

NAME: str = "find_definition"
DESCRIPTION: str = "Find syntactic Python or Java declarations by name or qualified suffix."
PARAMETERS: dict = {
	"path": ("string", "Absolute file or directory path"),
	"symbol": ("string", "Name or qualified name such as Class.method"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return inspectSource(NAME, path, args, stop)
