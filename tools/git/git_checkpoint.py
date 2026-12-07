import threading
from pathlib import Path

from .._git import checkpoint

NAME: str = "git_checkpoint"
DESCRIPTION: str = "Save tracked working files under a local Git ref without moving HEAD or staging. Requires an initial commit. Excludes untracked files. Pass the ref to git_restore or git_compare."
PARAMETERS: dict = {
	"path": ("string", "Absolute repository root"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return checkpoint(path, stop)
