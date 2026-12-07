import threading
from pathlib import Path

from ._checks import execute

NAME: str = 'ping_host'
DESCRIPTION: str = 'Check reachability with one ICMP echo request.'
PARAMETERS: dict = {'host': ('string', 'One hostname or IP address')}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
