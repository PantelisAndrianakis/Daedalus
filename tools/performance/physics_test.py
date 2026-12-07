import threading
from pathlib import Path

from ._trace import checkTrace

NAME: str = "physics_test"
DESCRIPTION: str = "Check engine CSV assertions and return checked, failed and the first ten failures."
PARAMETERS: dict = {
	"path": ("string", "Absolute CSV path with case,expected,actual,tolerance (numeric, absolute)"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return checkTrace(path, stop, True)
