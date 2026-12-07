import threading
from pathlib import Path

from .._git import inspectRepository

NAME: str = "git_diff"
DESCRIPTION: str = "Show tracked changes, unstaged by default."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository directory"),
	"staged": ("boolean?", "Show staged changes instead"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	options: list[str] = ["diff", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all"]
	if args.get("staged"):
		options.append("--cached")

	return inspectRepository(path, options, stop)
