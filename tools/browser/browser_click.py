import threading
from pathlib import Path

from ._session import execute

NAME: str = "browser_click"
DESCRIPTION: str = "Click one matching element in the active page."
PARAMETERS: dict = {
	"selector": ("string", "Unique CSS selector"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, args, stop)
