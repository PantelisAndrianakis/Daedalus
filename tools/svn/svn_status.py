import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_status'
DESCRIPTION: str = 'Show local SVN changes and conflicts.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string?', 'Relative working copy target, default current directory')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
