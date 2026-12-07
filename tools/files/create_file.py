import threading
from pathlib import Path

NAME: str = "create_file"
DESCRIPTION: str = "Create a new UTF-8 text file in an existing directory. Never overwrites."
PARAMETERS: dict = {
	"path": ("string", "Absolute new file path"),
	"content": ("string", "Full file text"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	with path.open("xb") as output:
		output.write(args["content"].encode("utf-8"))
	return f"Created {path}"
