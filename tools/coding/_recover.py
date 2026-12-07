import hashlib
import threading
from contextlib import closing
from pathlib import Path

from ._history import State, apply, capture, database, files, preview

def recover(name: str, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	session: str = args.get("_session", "")
	undo: bool = name == "undo_last_edit"
	with closing(database(session)) as db:
		if undo:
			row: tuple | None = db.execute("SELECT id,root FROM history WHERE kind='edit' ORDER BY rowid DESC LIMIT 1").fetchone()
		else:
			row = db.execute("SELECT id,root FROM history WHERE id=?", (args["snapshot"],)).fetchone()

		if row is None:
			raise ValueError("No matching snapshot in this chat.")
		key, root = row
		saved: State = {}
		modes: dict[Path, int] = {}
		digests: dict[Path, bytes | None] = {}
		for raw, data, mode, digest in db.execute("SELECT path,data,mode,digest FROM files WHERE id=?", (key,)):
			file: Path = Path(raw)
			saved[file] = data
			modes[file] = mode
			digests[file] = digest

	if name == "compare_snapshot":
		if root and Path(root).is_dir():
			for file in files(Path(root), stop):
				saved.setdefault(file, None)
		return preview(saved, capture(list(saved))) or "No changes."

	current: State = capture(list(saved))
	if undo:
		for file, data in current.items():
			if (hashlib.sha256(data).digest() if data is not None else None) != digests[file]:
				raise ValueError(f"File changed after the edit: {file}. Compare snapshot {key} before restoring.")

	result: str = apply(name, args, stop, snapshots, current, saved, modes)
	if undo and result.startswith("Snapshot "):
		with closing(database(session)) as db, db:
			db.execute("UPDATE history SET kind='undone' WHERE id IN (?,?)", (key, result.split()[1]))
	return result
