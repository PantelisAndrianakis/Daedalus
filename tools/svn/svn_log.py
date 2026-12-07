import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_log'
DESCRIPTION: str = 'Read recent SVN revision history.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'target': ('string?', 'Relative working copy target, default current directory'), 'limit': ('integer?', 'Positive revision count, default 10')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
