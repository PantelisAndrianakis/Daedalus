import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_update'
DESCRIPTION: str = 'Update the working copy, postponing conflicts and skipping externals.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string?', 'Relative working copy target, default current directory'), 'revision': ('integer?', 'Revision number, default HEAD')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
