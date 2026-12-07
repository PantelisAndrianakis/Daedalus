import threading
from pathlib import Path

NAME: str = "search_memory"
DESCRIPTION: str = "Search saved user preferences, chat summaries and messages. Results are shared with the active provider."
PARAMETERS: dict = {
	"query": ("string", "Literal text to search"),
	"project": ("string?", "Restrict to a project name or Ungrouped"),
	"limit": ("integer?", "Up to 20, default 6"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import json
	from ..coding_tools import Cancelled

	root: Path = args["_services"]["memory"]
	query: str = args["query"].strip().casefold()
	limit: int = args.get("limit", 6)
	if not query or not 1 <= limit <= 20:
		raise ValueError("Provide a nonempty query and limit from 1 to 20.")
	project: str = args.get("project", "").casefold()
	hits: list[str] = []
	files: list[Path] = [] if project else [root / "memory.json"]
	for folder in root.iterdir():
		if folder.is_dir() and folder.resolve() == folder and (not project or folder.name.casefold() == project):
			files.extend(folder.glob("*.json"))

	for file in files:
		if stop.is_set():
			raise Cancelled("Stopped.")
		if not file.is_file() or file.resolve() != file or file.stat().st_size > 32000000:
			continue
		try:
			data: dict = json.loads(file.read_text(encoding="utf-8"))
		except (OSError, ValueError):
			continue
		if not isinstance(data, dict):
			continue
		texts: list[str] = []
		if file.name == "memory.json":
			texts.extend(data.values())
		else:
			texts.append((data.get("summary") or {}).get("text", ""))
			for message in reversed(data.get("messages", [])):
				texts.append(message.get("content", ""))

		for text in texts:
			if not isinstance(text, str):
				continue
			index: int = text.casefold().find(query)
			if index < 0:
				continue
			excerpt: str = " ".join(text[max(index - 110, 0):index + 210].split())
			if args["_services"]["private"].search(excerpt):
				continue
			hits.append(f"{file.relative_to(root)} | {excerpt}")
			if len(hits) == limit:
				return "\n".join(hits)
	return "\n".join(hits) or "No matching excerpts."
