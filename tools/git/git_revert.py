import threading
from pathlib import Path

from .._git import inspectRepository, revision

NAME: str = "git_revert"
DESCRIPTION: str = "Undo one non-merge commit by creating a local inverse commit. Requires a clean index and tracked working tree."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository root"),
	"revision": ("string", "Commit hash, branch, tag or checkpoint ref"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	commit: str = revision(path, args["revision"], stop)
	status: str = inspectRepository(path, ["--literal-pathspecs", "status", "--porcelain", "--untracked-files=no"], stop)
	if status != "No changes.":
		raise ValueError("Commit or stash tracked changes before reverting.")
	try:
		inspectRepository(path, ["--literal-pathspecs", "revert", "--no-edit", commit], stop)
	except ValueError as error:
		raise ValueError(f"{error} Check git_status. If a revert is in progress, resolve conflicts or use git revert --abort.") from error
	snapshots.clear()
	return "Created revert commit " + revision(path, "HEAD", stop)
