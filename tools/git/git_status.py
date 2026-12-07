import threading
from pathlib import Path

from .._git import inspectRepository

NAME: str = "git_status"
DESCRIPTION: str = "Show branch, staged, unstaged and untracked files."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository directory"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return inspectRepository(path, ["status", "--short", "--branch", "--ignore-submodules=all"], stop)
