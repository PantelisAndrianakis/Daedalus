import threading
from pathlib import Path

from .._symbols import inspectSource

NAME: str = "find_callers"
DESCRIPTION: str = "Find enclosing callers of direct Python or Java calls by simple name. Does not resolve receiver types."
PARAMETERS: dict = {
	"path": ("string", "Absolute file or directory path"),
	"symbol": ("string", "Simple identifier"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return inspectSource(NAME, path, args, stop)
