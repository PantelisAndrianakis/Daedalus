import threading
from pathlib import Path

from .._git import inspectRepository, revision

NAME: str = "git_compare"
DESCRIPTION: str = "Compare two Git revisions or checkpoints and return the patch."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository root"),
	"base": ("string", "Commit hash, branch, tag or checkpoint ref"),
	"revision": ("string", "Commit hash, branch, tag or checkpoint ref"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	base: str = revision(path, args["base"], stop)
	target: str = revision(path, args["revision"], stop)
	return inspectRepository(path, ["diff", "--no-ext-diff", "--no-textconv", base, target, "--"], stop)
