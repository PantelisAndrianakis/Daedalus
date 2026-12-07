import threading
from pathlib import Path

from ._trace import checkTrace

NAME: str = "collision_test"
DESCRIPTION: str = "Check engine CSV assertions and return checked, failed and the first ten failures."
PARAMETERS: dict = {
	"path": ("string", "Absolute CSV path with case,expected,actual (true or false)"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return checkTrace(path, stop, False)
