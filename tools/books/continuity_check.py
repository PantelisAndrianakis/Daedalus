import threading
from pathlib import Path

from ._book import execute

NAME: str = 'continuity_check'
DESCRIPTION: str = 'Ask the selected model to review contradictions, chronology and plot holes using saved memory and chapter text.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'chapter': ('integer', 'Chapter number starting at 1'), 'focus': ('string?', 'Additional review criteria')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
