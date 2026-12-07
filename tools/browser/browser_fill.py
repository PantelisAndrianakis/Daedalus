import threading
from pathlib import Path

from ._session import execute

NAME: str = "browser_fill"
DESCRIPTION: str = "Replace the content of one editable field. Never supply credentials."
PARAMETERS: dict = {
	"selector": ("string", "Unique CSS selector"),
	"text": ("string", "Replacement text"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return execute(NAME, args, stop)
