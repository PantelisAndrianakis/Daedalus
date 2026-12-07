import threading
from pathlib import Path

from ._client import execute

NAME: str = 'svn_merge'
DESCRIPTION: str = 'Preview an SVN merge into the working copy. Set apply=true to modify it.'
PARAMETERS: dict = {'path': ('string', 'Absolute working copy directory, or new destination directory for init/checkout'), 'url': ('string', 'Repository URL without credentials'), 'base': ('integer?', 'Start revision, supply both revisions or neither'), 'revision': ('integer?', 'End revision'), 'apply': ('boolean?', 'Apply merge, default false')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop, snapshots)
