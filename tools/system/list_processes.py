import threading
from pathlib import Path

import psutil

NAME: str = "list_processes"
DESCRIPTION: str = "List up to 150 local process IDs and names without command lines."
PARAMETERS: dict = {
	"name": ("string?", "Case-insensitive name substring"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	query: str = args.get("name", "").casefold()
	lines: list[str] = []
	for process in psutil.process_iter(["pid", "name"]):
		name: str = process.info["name"] or ""
		if query in name.casefold():
			lines.append(f"{process.pid} {name}")
			if len(lines) >= 150:
				break
	return "\n".join(lines) or "No matching processes."
