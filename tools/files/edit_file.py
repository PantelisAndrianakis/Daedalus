import codecs
import os
import stat
import tempfile
import threading
from pathlib import Path

from ..coding_tools import Cancelled

NAME: str = "edit_file"
DESCRIPTION: str = "Replace one unique exact substring in an existing file. Read the file first. Preserve indentation."
PARAMETERS: dict = {
	"path": ("string", "Absolute file path"),
	"old": ("string", "Exact existing text"),
	"new": ("string", "Replacement text"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	original: bytes = snapshots[path]
	updated: str = args["updated"]
	data: bytes = path.read_bytes()
	if data != original:
		snapshots.pop(path)
		raise ValueError("File changed since reading. Read it again.")

	encoding: str = "utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8"
	with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
		temporary.write(updated.encode(encoding))

	try:
		os.chmod(temporary.name, stat.S_IMODE(path.stat().st_mode))
		if stop.is_set() or path.resolve() != path or path.read_bytes() != original:
			raise Cancelled("Stopped or file changed before writing.")
		os.replace(temporary.name, path)
	finally:
		Path(temporary.name).unlink(missing_ok=True)

	snapshots.pop(path)
	return f"Edited {path}"
