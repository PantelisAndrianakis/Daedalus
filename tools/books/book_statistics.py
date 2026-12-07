import threading
from pathlib import Path

from ._book import execute

NAME: str = 'book_statistics'
DESCRIPTION: str = 'Count body words by chapter, estimate pages at 250 words and reading time at 200 words/minute.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'chapter': ('integer?', 'Chapter number, omit for entire manuscript')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
