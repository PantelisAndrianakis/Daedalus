import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_move'
DESCRIPTION: str = 'Schedule a local versioned file or directory rename.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string', 'Relative source'), 'to': ('string', 'Relative destination')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
