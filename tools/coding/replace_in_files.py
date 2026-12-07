import threading
from pathlib import Path
from ._history import State, apply, capture, files

NAME: str = "replace_in_files"
DESCRIPTION: str = "Preview and approve literal replacements across matching UTF-8 files. Skip binary and non-UTF-8 files."
PARAMETERS: dict = {
	"path": ("string", "Absolute directory"),
	"pattern": ("string", "File glob such as *.py, recursively"),
	"old": ("string", "Exact nonempty text"),
	"new": ("string", "Replacement text"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	old: str = args["old"]
	new: str = args["new"]
	if not old or old == new or not args["pattern"]:
		raise ValueError("Provide a glob and nonempty original text distinct from the replacement.")

	before: State = {}
	after: State = {}
	skipped: int = 0
	for file, data in capture(files(path, stop, args["pattern"])).items():
		if data is None or b"\0" in data:
			skipped += 1
			continue
		try:
			text: str = data.decode("utf-8")
		except UnicodeError:
			skipped += 1
			continue

		ending: str = "\r\n" if "\r\n" in text else "\n"
		match: str = old.replace("\r\n", "\n").replace("\n", ending)
		if match not in text:
			continue
		replacement: str = new.replace("\r\n", "\n").replace("\n", ending)
		if len(data) + text.count(match) * max(0, len(replacement.encode()) - len(match.encode())) > 2000000 or len(data) > 2000000:
			raise ValueError(f"Edited files cannot exceed 2 MB: {file}")
		before[file] = data
		after[file] = text.replace(match, replacement).encode()
	return apply(NAME, args, stop, snapshots, before, after) + (f"\nSkipped {skipped} binary or non-UTF-8 files." if skipped else "")
