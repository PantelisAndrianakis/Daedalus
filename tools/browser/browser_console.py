import threading
from pathlib import Path

from ._session import execute

NAME: str = "browser_console"
DESCRIPTION: str = "Read recent console messages with common secret patterns masked."
PARAMETERS: dict = {}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, args, stop)
