import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_import"
DESCRIPTION: str = "Import a model into the project."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"source": ("string", "Absolute existing .obj, .stl, .glb or .gltf file"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
