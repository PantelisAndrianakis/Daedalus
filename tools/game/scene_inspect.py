import threading
from pathlib import Path

from ..coding_tools import Cancelled

NAME: str = "scene_inspect"
DESCRIPTION: str = "Inspect Godot text scenes, Unity text scenes and prefabs, glTF or JSON scene files for nodes and dependencies."
PARAMETERS: dict = {
	"path": ("string", "Absolute scene file"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import json
	import re

	nodes: list = []
	references: list = []
	suffix: str = path.suffix.lower()
	if suffix in (".json", ".gltf"):
		data = json.loads(path.read_text(encoding="utf-8-sig"))
		if not isinstance(data, dict) or not any(key in data for key in ("nodes", "objects", "scenes")):
			raise ValueError("Expected a scene object with nodes, objects or scenes.")
		nodes = data.get("nodes", data.get("objects", data.get("scenes")))
		if not isinstance(nodes, list):
			raise ValueError("Expected an array of scene objects.")
		for entry in data.get("images", []) + data.get("buffers", []):
			uri: str = entry.get("uri", "")
			if uri and not uri.startswith("data:"):
				references.append(uri)
	elif suffix in (".tscn", ".unity", ".prefab"):
		with path.open(encoding="utf-8-sig") as stream:
			for line in stream:
				if stop.is_set():
					raise Cancelled("Scene inspection stopped.")
				line = line.strip()
				if suffix == ".tscn":
					if line.startswith(("[node ", "[ext_resource ")):
						entry = dict(re.findall(r'(\w+)="([^"]*)"', line))
						if line.startswith("[node "):
							nodes.append(entry)
						elif "path" in entry:
							references.append(entry["path"])
				else:
					if line.startswith("m_Name: ") and line[8:].strip():
						nodes.append(line[8:].strip())
					references.extend(re.findall(r"guid:\s*([0-9a-fA-F]{32})", line))
	else:
		raise ValueError("Export binary scenes as text or glTF to inspect them.")
	return json.dumps({"node_count": len(nodes), "nodes": nodes[:100], "references": list(dict.fromkeys(references))[:100]}, ensure_ascii=False)
