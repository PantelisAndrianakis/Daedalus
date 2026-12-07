import threading
from pathlib import Path

from . import create_file, edit_file

NAME: str = "write_file"
DESCRIPTION: str = "Create or replace a UTF-8 file with an undo snapshot under Autonomous plus Desktop Full control. Use create_file for exclusive creation."
PARAMETERS: dict = {
	"path": ("string", "Absolute file path"),
	"content": ("string", "Complete replacement text"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	original: bytes | None = args["_before"][path]
	if original is None:
		return create_file.run(path, args, stop, snapshots)
	if b"\0" in original:
		raise ValueError("Expected a text file.")

	text: str = original.decode("utf-8-sig")
	content: str = args["content"]
	if "\r\n" in text:
		content = content.replace("\r\n", "\n").replace("\n", "\r\n")

	snapshots[path] = original
	return edit_file.run(path, {"updated": content}, stop, snapshots)
