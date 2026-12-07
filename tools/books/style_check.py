import threading
from pathlib import Path

from ._book import execute

NAME: str = 'style_check'
DESCRIPTION: str = 'Ask the selected model to review voice, tense, prose style and consistency using saved memory and chapter text.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'chapter': ('integer', 'Chapter number starting at 1'), 'focus': ('string?', 'Additional review criteria')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
