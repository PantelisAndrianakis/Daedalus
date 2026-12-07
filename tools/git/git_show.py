import threading
from pathlib import Path

from .._git import inspectRepository, revision

NAME: str = "git_show"
DESCRIPTION: str = "Inspect one commit with its message and patch. For checkpoints compare against its first parent."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository root"),
	"revision": ("string", "Commit hash, branch, tag or checkpoint ref"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	commit: str = revision(path, args["revision"], stop)
	return inspectRepository(path, ["show", "--first-parent", "--no-ext-diff", "--no-textconv", "--no-show-signature", commit, "--"], stop)
