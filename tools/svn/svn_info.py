import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_info'
DESCRIPTION: str = 'Inspect SVN repository and working copy metadata.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string?', 'Relative working copy target, default current directory')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
