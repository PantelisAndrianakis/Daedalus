import threading
from pathlib import Path

from ._book import execute

NAME: str = 'book_compile'
DESCRIPTION: str = 'Combine chapters in numeric order as a fresh Markdown manuscript.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
