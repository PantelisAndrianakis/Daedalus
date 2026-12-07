import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_create"
DESCRIPTION: str = "Add a mesh primitive."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"kind": ("string", "cube, sphere, cylinder, plane, cone, torus or monkey"),
	"name": ("string", "Exact object name"),
	"location": ("string?", "JSON XYZ array"),
	"rotation": ("string?", "JSON Euler XYZ degrees"),
	"scale": ("string?", "JSON XYZ array"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
