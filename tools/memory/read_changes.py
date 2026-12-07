import threading
from pathlib import Path

NAME: str = "read_changes"
DESCRIPTION: str = "Compare a text file with its last inspection in this chat and store a fresh local baseline."
PARAMETERS: dict = {
	"path": ("string", "Absolute UTF-8 file"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from ._index import database
	from contextlib import closing
	import difflib
	import zlib

	if not path.is_file() or path.stat().st_size > 1000000:
		raise ValueError("Select one text file up to 1 MB.")
	data: bytes = path.read_bytes()
	if b"\0" in data:
		raise ValueError("Binary file.")
	text: str = data.decode("utf-8-sig")
	key: tuple = (args["_session"], str(path))
	with closing(database()) as db, db:
		db.execute("CREATE TABLE IF NOT EXISTS baselines(session TEXT, file TEXT, data BLOB, PRIMARY KEY(session,file))")
		row: tuple | None = db.execute("SELECT data FROM baselines WHERE session=? AND file=?", key).fetchone()
		previous: str | None = zlib.decompress(row[0]).decode("utf-8-sig") if row else None
		if previous == text:
			return "Unchanged."
		if stop.is_set():
			raise ValueError("Stopped.")
		db.execute("INSERT OR REPLACE INTO baselines VALUES(?,?,?)", (*key, zlib.compress(data)))
		if previous is None:
			return "Saved initial baseline. Call again to see changes."
		diff: str = "".join(difflib.unified_diff(previous.splitlines(True), text.splitlines(True), "previous", "current"))
		return diff[:10000] + ("\n[Diff truncated]" if len(diff) > 10000 else "")
