import threading
from pathlib import Path

from ._book import execute

NAME: str = 'book_revision'
DESCRIPTION: str = 'List, compare or restore a saved chapter. Restore snapshots the current draft first.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'chapter': ('integer', 'Chapter number starting at 1'), 'revision': ('string?', 'Revision ID to compare'), 'restore': ('boolean?', 'Restore that revision')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
