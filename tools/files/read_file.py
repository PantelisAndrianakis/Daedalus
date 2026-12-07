import threading
from pathlib import Path

NAME: str = "read_file"
DESCRIPTION: str = "Read a UTF-8 text file before editing. Pages start at line 1."
PARAMETERS: dict = {
	"path": ("string", "Absolute file path"),
	"line": ("integer?", "Optional first line"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	data: bytes = path.read_bytes()
	if b"\0" in data:
		raise ValueError("Binary file.")

	lines: list[str] = data.decode("utf-8-sig").splitlines(keepends=True)
	snapshots[path] = data
	start: int = args.get("line", 1) - 1
	page: list[str] = []
	size: int = 0
	for line in lines[start:start + 150]:
		if size + len(line) > 4800 and page:
			break
		page.append(line[:4800])
		size += len(line)

	return f"From line {start + 1}, {len(page)} of {len(lines)} lines:\n" + "".join(page)
