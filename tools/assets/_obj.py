import math
import threading
from pathlib import Path

def readMesh(path: Path, stop: threading.Event) -> tuple[list, list]:
	if path.suffix.lower() != ".obj" or not path.is_file() or path.stat().st_size > 16000000:
		raise ValueError("Choose a Wavefront OBJ file up to 16 MB.")

	vertices: list = []
	faces: list = []
	with path.open(encoding="utf-8-sig") as source:
		for line in source:
			if stop.is_set():
				raise ValueError("Stopped.")

			if len(line) > 65536:
				raise ValueError("OBJ line exceeds 65536 characters.")

			fields: list[str] = line.partition("#")[0].split()
			if not fields:
				continue

			if fields[0] == "v":
				point: tuple = tuple(float(value) for value in fields[1:4])
				if len(point) != 3 or not all(math.isfinite(value) and abs(value) <= 1e30 for value in point):
					raise ValueError("Invalid OBJ coordinates.")

				vertices.append(point)
			elif fields[0] == "f":
				if len(fields) != 4:
					raise ValueError("Triangulate the OBJ before processing.")

				face: list[int] = []
				for token in fields[1:]:
					index: int = int(token.partition("/")[0])
					index = index - 1 if index > 0 else len(vertices) + index
					if not 0 <= index < len(vertices) or index in face:
						raise ValueError("Invalid OBJ triangle index.")

					face.append(index)

				faces.append(tuple(face))

			if len(vertices) > 200000 or len(faces) > 200000:
				raise ValueError("Limit the OBJ to 200000 vertices and 200000 triangles.")

	if not faces:
		raise ValueError("No OBJ triangles found.")
	return vertices, faces

def bounds(vertices: list) -> tuple[list, list]:
	minimum: list = []
	maximum: list = []
	for axis in range(3):
		minimum.append(min(vertex[axis] for vertex in vertices))
		maximum.append(max(vertex[axis] for vertex in vertices))
	return minimum, maximum
