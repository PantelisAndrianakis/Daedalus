import threading
from pathlib import Path

from ._session import execute

NAME: str = "browser_open"
DESCRIPTION: str = "Open an HTTP or HTTPS page in a dedicated Chromium session for this chat. Pages can access local services."
PARAMETERS: dict = {
	"url": ("string", "Absolute URL without credentials"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, args, stop)
