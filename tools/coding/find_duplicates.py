import threading
from pathlib import Path
import hashlib

from ._history import files

NAME: str = "find_duplicates"
DESCRIPTION: str = "Locate repeated blocks of consecutive lines ignoring leading and trailing whitespace."
PARAMETERS: dict = {
	"path": ("string", "Absolute source file or directory"),
	"pattern": ("string?", "Optional source glob, default *"),
	"lines": ("integer?", "Minimum block length, 2 to 50, default 6"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	count: int = args.get("lines", 6)
	if not 2 <= count <= 50:
		raise ValueError("Choose 2 to 50 lines.")
	seen: dict[bytes, tuple[Path, int]] = {}
	output: list[str] = []
	for file in files(path, stop, args.get("pattern", "*")):
		if file.stat().st_size > 2000000:
			continue
		try:
			text: str = file.read_text(encoding="utf-8-sig")
		except UnicodeError:
			continue
		if "\0" in text:
			continue
		lines: list[str] = [line.strip() for line in text.splitlines()]
		nextLine: int = 0
		for index in range(len(lines) - count + 1):
			if len(seen) >= 200000 or len(output) >= 100:
				return "\n".join(output) + "\n[scan truncated]"
			if index < nextLine or not lines[index]:
				continue
			block: list[str] = lines[index:index + count]
			if not block[-1]:
				continue
			key: bytes = hashlib.sha256("\n".join(block).encode()).digest()
			previous: tuple[Path, int] | None = seen.get(key)
			if previous is None:
				seen[key] = (file, index)
			elif previous[0] != file or previous[1] + count <= index:
				output.append(f"{previous[0]}:{previous[1] + 1} matches {file}:{index + 1} ({count} lines)")
				nextLine = index + count
	return "\n".join(output) or "No duplicate blocks found."
