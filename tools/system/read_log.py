import threading
from pathlib import Path

from ._sensitive import redact

NAME: str = "read_log"
DESCRIPTION: str = "Read the tail of a UTF-8 log with common secrets masked. Unrecognized sensitive text can remain."
PARAMETERS: dict = {
	"path": ("string", "Absolute log file path"),
	"lines": ("integer?", "Last 1 to 200 lines, default 50"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	lines: int = args.get("lines", 50)
	if not 1 <= lines <= 200 or not path.is_file():
		raise ValueError("Choose a regular log file and 1 to 200 lines.")

	with path.open("rb") as file:
		size: int = file.seek(0, 2)
		file.seek(max(0, size - 65536))
		data: bytes = file.read(65536)
	if b"\0" in data:
		raise ValueError("Expected a text log.")

	text: list[str] = data.decode("utf-8-sig", errors="replace").splitlines()
	if size > 65536 and text:
		text.pop(0)
	return redact("\n".join(text[-lines:]))[-8000:] or "No complete log lines."
