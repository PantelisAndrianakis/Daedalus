import threading
from pathlib import Path

from .._git import inspectRepository, selectedFiles

NAME: str = "git_unstage"
DESCRIPTION: str = "Unstage selected files while keeping working copies."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository root"),
	"files": ("string", "Exact relative file paths, one per line"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	items: list[str] = selectedFiles(path, args["files"])
	for item in items:
		staged: str = inspectRepository(path, ["--literal-pathspecs", "diff", "--cached", "--no-renames", "--name-only", "-z", "--", item], stop)
		if staged != item + "\0":
			raise ValueError("Expected a staged file: " + item)
	if inspectRepository(path, ["--literal-pathspecs", "rev-parse", "--revs-only", "HEAD"], stop) == "No changes.":
		inspectRepository(path, ["--literal-pathspecs", "rm", "--cached", "--quiet", "--", *items], stop)
	else:
		inspectRepository(path, ["--literal-pathspecs", "restore", "--staged", "--", *items], stop)
	return f"Unstaged {len(items)} file(s). Working files unchanged."
