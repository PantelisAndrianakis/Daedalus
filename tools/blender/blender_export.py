import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_export"
DESCRIPTION: str = "Export the scene to a new OBJ, STL or GLB file."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"output": ("string", "Absolute new file path"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
