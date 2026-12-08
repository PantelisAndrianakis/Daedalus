import threading
from collections import deque
from pathlib import Path

from ._sensitive import redact

NAME: str = "read_log"
DESCRIPTION: str = "Read the tail of a UTF-8 log with common secrets masked. Unrecognized sensitive text can remain."
PARAMETERS: dict = {
	"path": ("string", "Absolute log file path"),
	"lines": ("integer?", "Number of last lines, default 50"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	lines: int = args.get("lines", 50)
	if lines < 1 or not path.is_file():
		raise ValueError("Choose a regular log file and 1 or more lines.")

	with path.open("rb") as file:
		data: bytes = b"".join(deque(file, maxlen=lines))
	if b"\0" in data:
		raise ValueError("Expected a text log.")

	return redact("\n".join(data.decode("utf-8-sig", errors="replace").splitlines())) or "No complete log lines."
