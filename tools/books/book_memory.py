import threading
from pathlib import Path

from ._book import execute

NAME: str = 'book_memory'
DESCRIPTION: str = 'Recall chapter summaries, outline, characters, world, timeline and references before drafting. Search by keyword.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'query': ('string?', 'Filter by keyword')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
