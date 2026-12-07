import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_open"
DESCRIPTION: str = "Open an existing project or initialize an empty project. Live mode refuses unsaved changes."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"create": ("boolean?", "Create only if the file does not exist"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
