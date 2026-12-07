import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_add'
DESCRIPTION: str = 'Schedule a file or directory for SVN addition.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string', 'Relative path to add')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
