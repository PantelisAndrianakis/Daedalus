import threading
from pathlib import Path

from ._book import execute

NAME: str = 'repetition_check'
DESCRIPTION: str = 'Rank repeated phrases in a chapter or book.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'chapter': ('integer?', 'Chapter number, omit for entire manuscript'), 'size': ('integer?', 'Words per phrase, default 4')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
