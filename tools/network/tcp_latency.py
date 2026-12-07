import threading
from pathlib import Path

from ._checks import execute

NAME: str = 'tcp_latency'
DESCRIPTION: str = 'Measure TCP connection time without sending application data.'
PARAMETERS: dict = {'host': ('string', 'One hostname or IP address'), 'port': ('integer?', 'TCP port, default 443')}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
