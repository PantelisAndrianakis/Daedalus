import threading
from pathlib import Path

from ._packets import execute

NAME: str = 'sniff_packets'
DESCRIPTION: str = 'Sniff live local IP traffic on one authorized adapter. Return metadata only. Windows IPv4 needs administrator rights, Linux needs raw socket access.'
PARAMETERS: dict = {'interface': ('string', 'Exact local adapter name from network_interfaces'), 'seconds': ('integer?', 'Positive sample duration in seconds, default 3'), 'ip': ('string?', 'Match either endpoint IP'), 'port': ('integer?', 'Match either TCP or UDP port')}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
