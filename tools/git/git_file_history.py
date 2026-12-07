import threading
from pathlib import Path

from .._git import inspectRepository, selectedFiles

NAME: str = "git_file_history"
DESCRIPTION: str = "List commits for a file, following renames."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository root"),
	"file": ("string", "Relative file path"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	items: list[str] = selectedFiles(path, args["file"])
	if len(items) != 1:
		raise ValueError("Select one file.")
	return inspectRepository(path, ["--literal-pathspecs", "log", "--follow", "--format=%h %ad %s", "--date=short", "--no-show-signature", "--", items[0]], stop)
