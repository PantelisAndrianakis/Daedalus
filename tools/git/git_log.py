import threading
from pathlib import Path

from .._git import inspectRepository

NAME: str = "git_log"
DESCRIPTION: str = "Show recent commits or list local Daedalus checkpoint refs for git_restore."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository directory"),
	"checkpoints": ("boolean?", "List local checkpoints instead of branch history"),
	"limit": ("integer?", "Number of commits from 1 to 100, default 10"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	limit: int = args.get("limit", 10)
	if not 1 <= limit <= 100:
		raise ValueError("Use a limit from 1 to 100.")

	if args.get("checkpoints"):
		return inspectRepository(path, ["for-each-ref", "--sort=-refname", f"--count={limit}", "--format=%(refname) %(objectname:short) %(subject)", "refs/daedalus/checkpoints/"], stop)
	return inspectRepository(path, ["log", "--no-show-signature", "--no-notes", "--format=%h %s", "-n", str(limit)], stop)
