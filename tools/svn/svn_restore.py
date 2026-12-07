import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_restore'
DESCRIPTION: str = 'Restore historical file content as a local change with a snapshot. Does not commit.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string', 'Exact relative file path'), 'revision': ('integer', 'Revision to restore')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
