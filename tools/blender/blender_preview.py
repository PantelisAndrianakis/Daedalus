import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_preview"
DESCRIPTION: str = "Render a 640 pixel wide quick camera preview to a new PNG for read_image."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"output": ("string", "Absolute new file path"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
