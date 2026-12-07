import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_revert'
DESCRIPTION: str = 'Snapshot then discard local SVN changes to one file.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string', 'Exact relative file path')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
