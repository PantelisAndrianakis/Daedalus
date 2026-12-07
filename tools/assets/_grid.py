import json
import threading
from collections import deque
from pathlib import Path

def checkGrid(grid: object) -> tuple[int, int]:
	if type(grid) is not list or not 1 <= len(grid) <= 512 or type(grid[0]) is not list:
		raise ValueError("Expected 1 to 512 rows of tile IDs.")

	width: int = len(grid[0])
	if not 1 <= width <= 512:
		raise ValueError("Expected 1 to 512 columns.")

	for row in grid:
		if type(row) is not list or len(row) != width:
			raise ValueError("Rows must be equal in length.")

		for tile in row:
			if type(tile) is not int or not 0 <= tile <= 65535:
				raise ValueError("Tile IDs must be integers from 0 to 65535.")
	return width, len(grid)

def readGrid(path: Path) -> list[list[int]]:
	if not path.is_file() or path.stat().st_size > 2000000:
		raise ValueError("Use a tile grid JSON file up to 2 MB.")

	grid: list[list[int]] = json.loads(path.read_text(encoding="utf-8"))
	checkGrid(grid)
	return grid

def routes(grid: list[list[int]], start: tuple[int, int], end: tuple[int, int] | None, stop: threading.Event) -> dict:
	width: int = len(grid[0])
	height: int = len(grid)
	queue: deque = deque()
	parents: dict = {}
	if grid[start[1]][start[0]] == 0:
		queue.append(start)
		parents[start] = None

	while queue:
		if stop.is_set():
			raise ValueError("Stopped.")

		current: tuple[int, int] = queue.popleft()
		if current == end:
			break

		x, y = current
		for neighbor in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
			nx, ny = neighbor
			if 0 <= nx < width and 0 <= ny < height and grid[ny][nx] == 0 and neighbor not in parents:
				parents[neighbor] = current
				queue.append(neighbor)
	return parents
