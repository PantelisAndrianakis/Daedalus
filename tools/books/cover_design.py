import threading
from pathlib import Path

from ._book import execute

NAME: str = 'cover_design'
DESCRIPTION: str = 'Generate an original geometric PNG book cover with title and author.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'background': ('string?', 'Background color, default navy'), 'accent': ('string?', 'Accent color, default gold')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
