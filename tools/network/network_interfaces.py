import threading
from pathlib import Path

from ._checks import execute

NAME: str = 'network_interfaces'
DESCRIPTION: str = 'List network adapters, IP addresses, link status, MTU and reported speed.'
PARAMETERS: dict = {}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, path, args, stop)
