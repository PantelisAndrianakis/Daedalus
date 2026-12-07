import threading
from pathlib import Path

NAME: str = "summarize_file"
DESCRIPTION: str = "Return a reusable structural summary of a UTF-8 source or text file, without running it."
PARAMETERS: dict = {
	"path": ("string", "Absolute UTF-8 file"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from ._index import database, describe
	from contextlib import closing
	import hashlib

	if not path.is_file() or path.stat().st_size > 1000000:
		raise ValueError("Select a text file up to 1 MB.")
	data: bytes = path.read_bytes()
	if b"\0" in data:
		raise ValueError("Binary file.")
	digest: str = hashlib.sha256(data).hexdigest()
	with closing(database()) as db, db:
		record: tuple | None = db.execute("SELECT summary FROM files WHERE root=? AND file=? AND stamp=?", ("summary", str(path), digest)).fetchone()
		if record:
			return record[0]
		summary: str = describe(path, data.decode("utf-8-sig"))
		db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?)", ("summary", str(path), digest, summary))
		return summary
