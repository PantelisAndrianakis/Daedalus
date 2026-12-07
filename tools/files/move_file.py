import threading
from pathlib import Path
import os

NAME: str = "move_file"
DESCRIPTION: str = "Move or rename a regular file on the same filesystem without overwriting."
PARAMETERS: dict = {
	"path": ("string", "Absolute file path"),
	"destination": ("string", "Absolute new file path"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	destination: Path = Path(args["destination"])
	if os.name == "nt":
		path.rename(destination)
	else:
		os.link(path, destination, follow_symlinks=False)
		path.unlink()

	snapshots.pop(path, None)
	return f"Moved {path} to {destination}"
