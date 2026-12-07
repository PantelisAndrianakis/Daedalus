import threading
from pathlib import Path

NAME: str = "level_validate"
DESCRIPTION: str = "Validate a rectangular JSON grid of integer tile IDs from 0 to 65535, up to 512 by 512."
PARAMETERS: dict = {
	"path": ("string", "Absolute JSON grid file"),
	"spawn": ("string?", "JSON [x,y] start on a zero tile"),
	"objectives": ("string?", "JSON array of [x,y] goals to check from spawn"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import json
	from ._grid import readGrid, routes

	grid: list[list[int]] = readGrid(path)
	report: dict = {"valid": True, "width": len(grid[0]), "height": len(grid)}
	if "spawn" in args or "objectives" in args:
		start = json.loads(args.get("spawn", "null"))
		goals = json.loads(args.get("objectives", "[]"))
		if not isinstance(goals, list):
			raise ValueError("Expected an array of goals.")
		for point in [start, *goals]:
			if not isinstance(point, list) or len(point) != 2 or any(type(n) is not int for n in point):
				raise ValueError("Supply spawn and goal coordinates as [x,y].")
		x, y = start
		if not 0 <= y < len(grid) or not 0 <= x < len(grid[0]) or grid[y][x]:
			raise ValueError("Spawn must be on an open tile inside the grid.")
		visited: dict = routes(grid, (x, y), None, stop)
		report["unreachable"] = [point for point in goals if tuple(point) not in visited]
		report["valid"] = not report["unreachable"]
	return json.dumps(report)
