import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_blame'
DESCRIPTION: str = 'Show revision and author for each line.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string', 'Exact relative file path'), 'revision': ('integer?', 'Revision number, default HEAD')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
