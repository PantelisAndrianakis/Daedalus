import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_delete'
DESCRIPTION: str = 'Schedule removal of a file or directory without force.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string', 'Relative path to remove')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
