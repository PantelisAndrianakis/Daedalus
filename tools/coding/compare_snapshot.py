import threading
from pathlib import Path
from ._recover import recover

NAME: str = "compare_snapshot"
DESCRIPTION: str = "Compare a snapshot with disk, including files added to a captured directory."
PARAMETERS: dict = {
	"snapshot": ("string", "Snapshot ID from this chat"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return recover(NAME, args, stop, snapshots)
