import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_resolve'
DESCRIPTION: str = 'Resolve one conflicted file after a snapshot.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string', 'Exact relative file path'), 'accept': ('string', 'working, mine-full, theirs-full, mine-conflict, theirs-conflict or base')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
