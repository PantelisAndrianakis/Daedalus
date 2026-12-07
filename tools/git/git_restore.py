import threading
from pathlib import Path

from .._git import inspectRepository, revision, selectedFiles

NAME: str = "git_restore"
DESCRIPTION: str = "Overwrite selected working files from a revision. Leaves staging unchanged. Requires regular files in the source revision."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository root"),
	"revision": ("string", "Commit hash, branch, tag or checkpoint ref"),
	"files": ("string", "Exact relative file paths, one per line"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from ..coding._history import recordEdit

	commit: str = revision(path, args["revision"], stop)
	items: list[str] = selectedFiles(path, args["files"])
	for item in items:
		entry: str = inspectRepository(path, ["--literal-pathspecs", "ls-tree", "-z", commit, "--", item], stop)
		if not entry.startswith(("100644 blob ", "100755 blob ")) or not entry.endswith("\t" + item + "\0"):
			raise ValueError("Expected a regular file in the specified revision: " + item)
	paths: list[Path] = [path / item for item in items]
	with recordEdit(paths, args["_session"]) as key:
		inspectRepository(path, ["--literal-pathspecs", "restore", "--source=" + commit, "--worktree", "--", *items], stop)
	for file in paths:
		snapshots.pop(file, None)
	return f"Restored {len(items)} file(s) from {commit}. Snapshot {key}"
