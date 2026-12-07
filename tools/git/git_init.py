import threading
from pathlib import Path

from .._git import inspectRepository

NAME: str = "git_init"
DESCRIPTION: str = "Create a local Git repository in an existing project folder. No files are staged or committed. Use git_commit for selected files."
PARAMETERS: dict = {
	"path": ("string", "Absolute project directory"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if not path.is_dir() or path == path.parent:
		raise ValueError("Choose an existing project directory.")
	for folder in (path, *path.parents):
		if (folder / ".svn").is_dir():
			raise ValueError(f"SVN working copy present at {folder}. Use svn_status.")
		marker: Path = folder / ".git"
		if marker.exists() or marker.is_symlink() or (folder / "HEAD").is_file() and (folder / "objects").is_dir():
			raise ValueError(f"Repository already present at {folder}. Use git_status.")
	inspectRepository(path, ["init", "--quiet", "--template="], stop)
	return f"Initialized local repository in {path}. No files committed."
