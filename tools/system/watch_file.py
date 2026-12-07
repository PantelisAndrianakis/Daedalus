import threading
from pathlib import Path
from os import stat_result
from stat import S_ISREG
from time import monotonic

from ..coding_tools import Cancelled

NAME: str = "watch_file"
DESCRIPTION: str = "Wait for creation, removal or a change to file metadata without reading file contents."
PARAMETERS: dict = {
	"path": ("string", "Absolute file path"),
	"seconds": ("integer?", "Wait 1 to 60 seconds, default 10"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	seconds: int = args.get("seconds", 10)
	if not 1 <= seconds <= 60:
		raise ValueError("Choose 1 to 60 seconds.")

	def metadata() -> tuple[int, int, int] | None:
		try:
			info: stat_result = path.lstat()
		except FileNotFoundError:
			return None
		if not S_ISREG(info.st_mode):
			raise ValueError("Expected a regular file.")
		return info.st_ino, info.st_size, info.st_mtime_ns

	initial: tuple | None = metadata()
	deadline: float = monotonic() + seconds
	while monotonic() < deadline:
		if stop.wait(min(0.2, max(0, deadline - monotonic()))):
			raise Cancelled("Stopped.")

		current: tuple | None = metadata()
		if current != initial:
			if current is None:
				return "File removed."
			return "File created." if initial is None else "File changed."
	return "Timed out without a change."
