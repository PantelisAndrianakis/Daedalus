import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_render"
DESCRIPTION: str = "Render the active camera to a new PNG using CPU Cycles."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"width": ("integer?", "Width 4 to 8192"),
	"height": ("integer?", "Height, 4 or more"),
	"samples": ("integer?", "Samples 1 to 1024"),
	"output": ("string", "Absolute new file path"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
