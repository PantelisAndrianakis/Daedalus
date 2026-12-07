import threading
from pathlib import Path
from ._history import capture

NAME: str = "read_range"
DESCRIPTION: str = "Read an inclusive range of numbered lines in a UTF-8 file."
PARAMETERS: dict = {
	"path": ("string", "Absolute file"),
	"start": ("integer", "First line, starting at 1"),
	"end": ("integer", "Last line, inclusive"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	start: int = args["start"]
	end: int = args["end"]
	if not 1 <= start <= end or end - start >= 500:
		raise ValueError("Provide 1 to 500 lines starting at line 1 or later.")

	data: bytes = capture([path])[path]
	if data is None or b"\x00" in data:
		raise ValueError("Expected a regular UTF-8 text file.")
	lines: list[str] = data.decode("utf-8-sig").splitlines()
	if start > len(lines):
		raise ValueError(f"File has only {len(lines)} lines.")
	result: str = "\n".join(f"{i + 1}: {lines[i]}" for i in range(start - 1, min(end, len(lines))))
	if len(result) > 30000:
		raise ValueError("Range exceeds 30000 characters. Narrow it.")
	if len(data) <= 2000000:
		snapshots[path] = data
	return result
