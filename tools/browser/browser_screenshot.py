import threading
from pathlib import Path

from ._session import execute

NAME: str = "browser_screenshot"
DESCRIPTION: str = "Save the visible browser viewport to a local PNG."
PARAMETERS: dict = {}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, args, stop)
