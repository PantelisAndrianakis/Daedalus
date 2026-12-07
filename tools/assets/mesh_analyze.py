import threading
from pathlib import Path

NAME: str = "mesh_analyze"
DESCRIPTION: str = "Count vertices and triangles and compute the bounding box of a triangulated Wavefront OBJ."
PARAMETERS: dict = {
	"path": ("string", "Absolute OBJ file"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import json
	from ._obj import bounds, readMesh

	vertices, faces = readMesh(path, stop)
	return json.dumps({"vertices": len(vertices), "triangles": len(faces), "bounds": bounds(vertices)})
