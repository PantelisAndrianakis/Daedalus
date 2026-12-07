import difflib
import threading
from io import StringIO
from pathlib import Path

NAME: str = "create_diff"
DESCRIPTION: str = "Preview a unified diff from a previously read UTF-8 file to proposed full content without writing. Pass the returned patch to apply_diff or save it with create_file."
PARAMETERS: dict = {
	"path": ("string", "Absolute path of the original file"),
	"content": ("string", "Proposed complete file text"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	original: str = snapshots[path].decode("utf-8-sig").replace("\r\n", "\n")
	updated: str = args["content"].replace("\r\n", "\n")
	if original == updated:
		raise ValueError("No changes.")

	parts: list[str] = []
	for line in difflib.unified_diff(StringIO(original).readlines(), StringIO(updated).readlines(), "a/" + path.name, "b/" + path.name):
		parts.append(line)
		if not line.endswith("\n"):
			parts.append("\n\\ No newline at end of file\n")
	return "".join(parts)
