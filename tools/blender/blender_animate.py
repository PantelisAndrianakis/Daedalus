import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_animate"
DESCRIPTION: str = "Insert object transform keyframes."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"frames": ("string", "JSON list of objects with frame (integer) and location, rotation (degrees) or scale (XYZ arrays)"),
	"name": ("string", "Exact object name"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
