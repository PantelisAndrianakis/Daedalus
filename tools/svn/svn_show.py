import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_show'
DESCRIPTION: str = 'Read a historical SVN text file.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string', 'Exact relative file path'), 'revision': ('integer?', 'Revision number, default HEAD')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
