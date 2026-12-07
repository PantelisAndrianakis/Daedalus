import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_init'
DESCRIPTION: str = 'Create a new local Subversion repository with svnadmin. Check it out separately.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
