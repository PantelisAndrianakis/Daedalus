import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_compare'
DESCRIPTION: str = 'Compare two SVN revisions.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string?', 'Relative working copy target, default current directory'), 'base': ('integer', 'First revision'), 'revision': ('integer', 'Second revision')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
