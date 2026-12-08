import os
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
	for folder, dirs, files in os.walk(path):
		dirs[:] = [entry for entry in dirs if entry not in (".git", ".svn", "node_modules", ".venv", "__pycache__") and Path(folder, entry).resolve() == Path(folder, entry)]
		for filename in files:
			if stop.is_set():
				raise Cancelled("Stopped.")
			file: Path = Path(folder, filename)
			try:
				if file.resolve() != file or not file.is_file():
					continue
				for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
					if args["query"] in line:
						hits.append(f"{file.relative_to(path)}:{number}: {line}")
			except (OSError, UnicodeError):
				continue

	return "\n".join(hits) or "No matches in searched text files."
