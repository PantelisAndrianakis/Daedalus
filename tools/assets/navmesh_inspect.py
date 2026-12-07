import threading
from pathlib import Path

NAME: str = "navmesh_inspect"
DESCRIPTION: str = "Inspect indexed triangle connectivity, boundary edges and non-manifold edges in a navigation OBJ."
PARAMETERS: dict = {
	"path": ("string", "Absolute triangulated OBJ file"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import json
	from ._obj import readMesh

	vertices, faces = readMesh(path, stop)
	edges: dict = {}
	neighbors: list[list[int]] = [[] for face in faces]
	for index, (a, b, c) in enumerate(faces):
		if stop.is_set():
			raise ValueError("Stopped.")

		for left, right in ((a, b), (b, c), (c, a)):
			key: tuple = (min(left, right), max(left, right))
			if key in edges:
				first, count = edges[key]
				neighbors[first].append(index)
				neighbors[index].append(first)
				edges[key] = (first, count + 1)
			else:
				edges[key] = (index, 1)

	visited: set[int] = set()
	regions: int = 0
	for index in range(len(faces)):
		if index in visited:
			continue

		regions += 1
		stack: list[int] = [index]
		while stack:
			node: int = stack.pop()
			if node not in visited:
				visited.add(node)
				stack.extend(neighbors[node])

	return json.dumps({"triangles": len(faces), "regions": regions, "boundaryEdges": sum(count == 1 for first, count in edges.values()), "nonManifoldEdges": sum(count > 2 for first, count in edges.values())})
