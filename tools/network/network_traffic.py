import threading
from pathlib import Path

from ._checks import execute

NAME: str = 'network_traffic'
DESCRIPTION: str = 'Measure adapter upload and download rates, packets, errors and drops.'
PARAMETERS: dict = {'interface': ('string', 'Exact local adapter name from network_interfaces'), 'seconds': ('integer?', 'Positive sample duration in seconds, default 3')}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
