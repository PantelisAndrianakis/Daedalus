import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_camera"
DESCRIPTION: str = "Add and activate a camera looking down its local negative Z axis."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"lens": ("integer?", "Focal length in millimeters"),
	"name": ("string", "Exact object name"),
	"location": ("string?", "JSON XYZ array"),
	"rotation": ("string?", "JSON Euler XYZ degrees"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
