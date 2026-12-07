import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_inspect"
DESCRIPTION: str = "Read scene objects, transforms, materials, camera and frame range."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"name": ("string?", "Exact object name, otherwise show up to 200 objects"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
