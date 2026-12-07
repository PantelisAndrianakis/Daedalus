import threading
from pathlib import Path

from .._git import inspectRepository

NAME: str = "git_commit"
DESCRIPTION: str = "Commit only explicitly listed files locally, including new, changed or deleted files. Review git_status and git_diff first. Never include secrets. Does not push."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository root"),
	"files": ("string", "Exact relative file paths, one per line. No folders or globs."),
	"message": ("string", "Commit message"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	marker: Path = path / ".git"
	if not marker.is_dir() or marker.resolve() != marker:
		raise ValueError("Choose a local repository root with a .git directory.")
	files: list[str] = []
	newFiles: list[str] = []
	for line in args["files"].splitlines():
		item: Path = Path(line)
		if not item.parts or item.anchor or ".." in item.parts or any(part.lower() == ".git" for part in item.parts) or ":" in line:
			raise ValueError("Specify individual relative project files.")
		target: Path = path / item
		if target.resolve() != target or target.is_symlink() or target.exists() and not target.is_file():
			raise ValueError("Use regular files inside the repository.")
		files.append(item.as_posix())
		if target.is_file():
			newFiles.append(item.as_posix())
		else:
			tracked: str = inspectRepository(path, ["--literal-pathspecs", "ls-files", "-z", "--", item.as_posix()], stop)
			if tracked != item.as_posix() + "\0":
				raise ValueError("Select an exact tracked file for deletion.")
	if not files or not args["message"].strip():
		raise ValueError("Provide a commit message and at least one file.")

	# Intent to add makes new files eligible for commit without staging their contents.
	if newFiles:
		inspectRepository(path, ["--literal-pathspecs", "add", "--intent-to-add", "--", *newFiles], stop)
	inspectRepository(path, ["--literal-pathspecs", "commit", "--quiet", "--only", "-m", args["message"], "--", *files], stop)
	return inspectRepository(path, ["log", "-1", "--format=%h %s", "--no-show-signature"], stop)
