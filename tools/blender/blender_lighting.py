import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_lighting"
DESCRIPTION: str = "Add a light."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"kind": ("string", "point, sun, spot or area"),
	"energy": ("integer?", "Nonnegative Blender light energy"),
	"name": ("string", "Exact object name"),
	"location": ("string?", "JSON XYZ array"),
	"rotation": ("string?", "JSON Euler XYZ degrees"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
