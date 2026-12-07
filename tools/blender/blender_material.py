import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_material"
DESCRIPTION: str = "Assign a new Principled material to an object."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"color": ("string", "JSON linear RGBA, each 0 to 1"),
	"metallic": ("integer?", "Percentage from 0 to 100"),
	"roughness": ("integer?", "Percentage from 0 to 100"),
	"name": ("string", "Exact object name"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
