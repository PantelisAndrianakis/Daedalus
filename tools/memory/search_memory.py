import threading
from pathlib import Path

NAME: str = "search_memory"
DESCRIPTION: str = "Search long-term memory: saved and learned facts, wiki pages, the record of each earlier chat (what was asked, done and left open) and the messages of every earlier chat, by words and by meaning. Results are shared with the active provider."
PARAMETERS: dict = {
	"query": ("string", "What to look for, as words or a question"),
	"project": ("string?", "Restrict to a project name or Ungrouped"),
	"limit": ("integer?", "Up to 20, default 6"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	query: str = args["query"].strip()
	limit: int = args.get("limit", 6)
	if not query or limit < 1:
		raise ValueError("Provide a nonempty query and a limit of 1 or more.")
	return args["_services"]["memory"](query, args.get("project", ""), min(limit, 20))
