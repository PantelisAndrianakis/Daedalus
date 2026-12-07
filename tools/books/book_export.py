import threading
from pathlib import Path

from ._book import execute

NAME: str = 'book_export'
DESCRIPTION: str = 'Export a new manuscript with ordered chapters.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'format': ('string', 'docx, pdf, epub, html or md')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
