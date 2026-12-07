import threading
from pathlib import Path

from ._checks import execute

NAME: str = 'dns_lookup'
DESCRIPTION: str = 'Resolve a hostname to IPv4 and IPv6 addresses using the system resolver.'
PARAMETERS: dict = {'host': ('string', 'One hostname or IP address')}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
