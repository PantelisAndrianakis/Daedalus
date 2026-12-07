import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_commit'
DESCRIPTION: str = 'Publish only named changes to the SVN repository. Directory targets commit their own properties only.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'files': ('string', 'Relative targets, one per line. Use . for root properties.'), 'message': ('string', 'Commit message')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
