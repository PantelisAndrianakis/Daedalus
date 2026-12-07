import threading
from pathlib import Path

from ._client import invoke

NAME: str = "blender_script"
DESCRIPTION: str = "Execute trusted Python with bpy and unrestricted user permissions. Set result for text output."
PARAMETERS: dict = {
	"path": ("string", "Absolute .blend path. Background edits save in place"),
	"live": ("boolean?", "Use the enabled live bridge instead of background Blender"),
	"code": ("string", "Full Python source"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return invoke(NAME, path, args, stop)
