import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_lock'
DESCRIPTION: str = 'Acquire a repository lock for a versioned file.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string', 'Exact relative file path')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
