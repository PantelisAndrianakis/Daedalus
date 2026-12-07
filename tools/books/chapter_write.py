import threading
from pathlib import Path

from ._book import execute

NAME: str = 'chapter_write'
DESCRIPTION: str = 'Create a numbered chapter. Supply original prose and a short memory summary.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'chapter': ('integer', 'Chapter number starting at 1'), 'title': ('string', 'Chapter title'), 'text': ('string', 'Chapter body'), 'summary': ('string?', 'Plot and facts for later chapters')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
