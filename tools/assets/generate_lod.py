import threading
from pathlib import Path

NAME: str = "generate_lod"
DESCRIPTION: str = "Simplify triangulated OBJ by grouping nearby vertices. Write geometry only to sibling _lod.obj."
PARAMETERS: dict = {
	"path": ("string", "Absolute triangulated OBJ file"),
	"cells": ("integer?", "Cells along longest axis, 1 to 4096. Lower means coarser. Default 16."),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import math
	from ._obj import bounds, readMesh

	cells: int = args.get("cells", 16)
	if not 1 <= cells <= 4096:
		raise ValueError("Use 1 to 4096 cells.")

	vertices, faces = readMesh(path, stop)
	minimum, maximum = bounds(vertices)
	step: float = max(high - low for low, high in zip(minimum, maximum)) / cells
	if step <= 0:
		raise ValueError("Mesh has no extent.")

	clusters: dict = {}
	remap: list[int] = []
	points: list = []
	for vertex in vertices:
		key: tuple = tuple(math.floor((coordinate - low) / step) for coordinate, low in zip(vertex, minimum))
		if key not in clusters:
			points.append(vertex)
			clusters[key] = len(points)

		remap.append(clusters[key])

	triangles: list = []
	seen: set = set()
	for face in faces:
		if stop.is_set():
			raise ValueError("Stopped.")

		triangle: tuple = tuple(remap[index] for index in face)
		unique: frozenset = frozenset(triangle)
		if len(unique) != 3 or unique in seen:
			continue

		a, b, c = triangle
		origin: tuple = points[a - 1]
		u: tuple = tuple(value - base for value, base in zip(points[b - 1], origin))
		v: tuple = tuple(value - base for value, base in zip(points[c - 1], origin))
		if u[1] * v[2] == u[2] * v[1] and u[2] * v[0] == u[0] * v[2] and u[0] * v[1] == u[1] * v[0]:
			continue

		seen.add(unique)
		triangles.append(triangle)

	if not triangles or len(triangles) == len(faces):
		raise ValueError("No usable triangle reduction. Try more cells for collapsed geometry or fewer for unchanged geometry.")

	target: Path = path.with_name(path.stem + "_lod.obj")
	with target.open("x", encoding="utf-8") as output:
		for x, y, z in points:
			output.write(f"v {x} {y} {z}\n")

		for a, b, c in triangles:
			output.write(f"f {a} {b} {c}\n")
	return str(target)
