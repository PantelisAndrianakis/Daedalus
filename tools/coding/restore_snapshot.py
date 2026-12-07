import threading
from pathlib import Path
from ._recover import recover

NAME: str = "restore_snapshot"
DESCRIPTION: str = "Restore captured file contents by snapshot ID after review. Keep unrelated additions."
PARAMETERS: dict = {
	"snapshot": ("string", "Snapshot ID from this chat"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return recover(NAME, args, stop, snapshots)
