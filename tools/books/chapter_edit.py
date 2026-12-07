import threading
from pathlib import Path

from ._book import execute

NAME: str = 'chapter_edit'
DESCRIPTION: str = 'Replace one exact unique passage and save the previous revision. Refresh the summary after changing facts.'
PARAMETERS: dict = {'path': ('string', 'Absolute book folder'), 'chapter': ('integer', 'Chapter number starting at 1'), 'old': ('string', 'Exact passage'), 'text': ('string', 'Replacement'), 'summary': ('string?', 'Updated summary')}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
