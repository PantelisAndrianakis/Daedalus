import threading
from pathlib import Path

from ._checks import execute

NAME: str = 'network_connections'
DESCRIPTION: str = 'List local TCP/UDP sockets, listening ports, endpoints and process IDs.'
PARAMETERS: dict = {'pid': ('integer?', 'Filter by process ID'), 'port': ('integer?', 'Filter by local or remote port'), 'listening': ('boolean?', 'Only listening TCP sockets')}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
