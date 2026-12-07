import threading
from pathlib import Path

NAME: str = "texture_atlas"
DESCRIPTION: str = "Pack sorted PNGs of mixed sizes into a sibling atlas folder with a PNG and JSON pixel rectangles."
PARAMETERS: dict = {
	"path": ("string", "Absolute PNG directory"),
	"columns": ("integer?", "Grid columns, default 4"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from ._images import pack

	return pack(path, args.get("columns", 4), stop, True)
