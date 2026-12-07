import threading
from pathlib import Path

from ._checks import execute

NAME: str = 'tls_certificate'
DESCRIPTION: str = 'Validate a TLS server certificate and show issuer, validity and protocol.'
PARAMETERS: dict = {'host': ('string', 'One hostname or IP address'), 'port': ('integer?', 'TCP port, default 443')}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
