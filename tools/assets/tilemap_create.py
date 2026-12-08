import threading
from pathlib import Path

NAME: str = "tilemap_create"
DESCRIPTION: str = "Create a JSON tile grid from rows of integer IDs. Zero is walkable."
PARAMETERS: dict = {
	"path": ("string", "Absolute unused .json output file"),
	"rows": ("string", "JSON array of rows, e.g. [[0,1],[0,0]]"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import json
	from ._grid import checkGrid

	if path.suffix.lower() != ".json":
		raise ValueError("Provide a .json destination.")

	grid: list[list[int]] = json.loads(args["rows"])
	checkGrid(grid)
	with path.open("x", encoding="utf-8") as output:
		json.dump(grid, output, separators=(",", ":"))
	return str(path)
