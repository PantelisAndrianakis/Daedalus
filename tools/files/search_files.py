import os
import time
import threading
from pathlib import Path

from ..coding_tools import Cancelled

NAME: str = "search_files"
DESCRIPTION: str = "Find literal text in UTF-8 files below a directory. Returns matching paths and line numbers."
PARAMETERS: dict = {
	"path": ("string", "Absolute directory path"),
	"query": ("string", "Literal text"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if not path.is_dir():
		raise ValueError("Directory does not exist.")

	hits: list[str] = []
	deadline: float = time.monotonic() + 15
	for folder, dirs, files in os.walk(path):
		dirs[:] = [entry for entry in dirs if entry not in (".git", ".svn", "node_modules", ".venv", "__pycache__") and Path(folder, entry).resolve() == Path(folder, entry)]
		for filename in files:
			if stop.is_set():
				raise Cancelled("Stopped.")
			if time.monotonic() >= deadline or len(hits) >= 50:
				return "\n".join(hits) + "\n[search limit reached]"

			file: Path = Path(folder, filename)
			try:
				if file.resolve() != file or not file.is_file() or file.stat().st_size > 1000000:
					continue
				for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
					if args["query"] in line:
						hits.append(f"{file.relative_to(path)}:{number}: {line[:200]}")
						if len(hits) >= 50:
							break
			except (OSError, UnicodeError):
				continue

	return "\n".join(hits) or "No matches in searched text files."
