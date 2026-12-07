import threading
from pathlib import Path

from ._session import execute

NAME: str = "browser_network"
DESCRIPTION: str = "Read recent HTTP methods, origins, resource types and status codes without paths, headers or bodies."
PARAMETERS: dict = {}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, args, stop)
