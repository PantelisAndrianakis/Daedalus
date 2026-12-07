import threading
from pathlib import Path

NAME: str = "pathfinding_test"
DESCRIPTION: str = "Find a shortest four-direction route through zero tiles in a JSON grid. Coordinates start at top left."
PARAMETERS: dict = {
	"path": ("string", "Absolute JSON grid file"),
	"startX": ("integer", "Start column"),
	"startY": ("integer", "Start row"),
	"endX": ("integer", "End column"),
	"endY": ("integer", "End row"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import json
	from ._grid import readGrid, routes

	grid: list[list[int]] = readGrid(path)
	width: int = len(grid[0])
	height: int = len(grid)
	start: tuple[int, int] = (args["startX"], args["startY"])
	end: tuple[int, int] = (args["endX"], args["endY"])
	for x, y in (start, end):
		if not 0 <= x < width or not 0 <= y < height:
			raise ValueError("Coordinates are outside the grid.")

	parents: dict = routes(grid, start, end, stop)
	if end not in parents:
		return json.dumps({"reachable": False, "steps": None, "path": []})

	route: list = []
	cursor: tuple[int, int] | None = end
	while cursor is not None:
		route.append(cursor)
		cursor = parents[cursor]

	route.reverse()
	return json.dumps({"reachable": True, "steps": len(route) - 1, "path": route[:256], "truncated": len(route) > 256})
