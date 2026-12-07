import threading
from pathlib import Path

from ._book import execute

NAME: str = 'word_count'
DESCRIPTION: str = 'Count words, characters and paragraphs in a book, text/Markdown file, DOCX or PDF.'
PARAMETERS: dict = {'path': ('string', 'Absolute book directory or document path'), 'chapter': ('integer?', 'Chapter number, omit for entire manuscript')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
