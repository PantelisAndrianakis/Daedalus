import threading
from pathlib import Path

from ._book import execute

NAME: str = 'character_manager'
DESCRIPTION: str = 'Read or save characters, traits and relationships in persistent book memory.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'key': ('string?', 'Entry name or date, omit to list'), 'text': ('string?', 'Save or replace this entry, omit to read')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
