import threading
from pathlib import Path

from ._book import execute

NAME: str = 'book_create'
DESCRIPTION: str = 'Create a book in a new folder with manuscript, memory, illustrations, references and revision history.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'title': ('string', 'Book title'), 'author': ('string?', 'Author name'), 'language': ('string?', 'Language tag, default en')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
