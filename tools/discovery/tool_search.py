import threading
from pathlib import Path

NAME: str = "tool_search"
DESCRIPTION: str = "Load tools for the next call. Supply comma-separated names or search keywords."
PARAMETERS: dict = {
	"query": ("string", "Names or keywords"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from ..coding_tools import findTools
	return "Loaded: " + ", ".join(findTools(args["query"], args.get("_goalMode", False), args.get("_desktopOn", False)))
