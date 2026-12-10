import threading
from pathlib import Path

from ._session import execute

NAME: str = "browser_dialog"
DESCRIPTION: str = "Choose how the page's alert, confirm and prompt boxes are answered. They are dismissed by default, so a confirm answers Cancel; accept them before repeating an action that needs OK. Lasts until the next browser_open."
PARAMETERS: dict = {
	"action": ("string", "accept or dismiss"),
	"text": ("string?", "What to type into a prompt box when accepting"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, args, stop)
