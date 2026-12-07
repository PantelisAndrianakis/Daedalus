import threading
from pathlib import Path

from .._symbols import inspectSource

NAME: str = "read_symbol"
DESCRIPTION: str = "Read a Python or Java declaration with its body. Supply its start line to distinguish overloads."
PARAMETERS: dict = {
	"path": ("string", "Absolute file path"),
	"symbol": ("string", "Name or qualified name such as Class.method"),
	"line": ("integer?", "Declaration start line from file_outline"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return inspectSource(NAME, path, args, stop)
