import threading
from pathlib import Path
from . import edit_file

NAME: str = "apply_patch"
DESCRIPTION: str = "Apply several unique exact replacements to one previously read file in one atomic edit."
PARAMETERS: dict = {
	"path": ("string", "Absolute file path"),
	"changes": ("string", "JSON array of objects with old and new text, applied in order"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return edit_file.run(path, args, stop, snapshots)
