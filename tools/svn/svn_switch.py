import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_switch'
DESCRIPTION: str = 'Switch working copy to a related branch URL, skipping externals.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'url': ('string', 'Repository URL without credentials'), 'revision': ('integer?', 'Revision number, default HEAD')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
