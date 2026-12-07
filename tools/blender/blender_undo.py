import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_undo"
DESCRIPTION: str = "Undo the last background edit from its backup or use live Blender undo."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
