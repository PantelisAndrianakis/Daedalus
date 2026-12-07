import difflib
import hashlib
import os
import sqlite3
import stat
import tempfile
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from ..coding_tools import Cancelled

STORE: Path = Path.home() / ".daedalus" / "history"
LIMIT: int = 64 * 1024 * 1024
State = dict[Path, bytes | None]

def files(root: Path, stop: threading.Event, pattern: str = "*") -> Iterator[Path]:
	if root.is_file():
		yield root
		return
	if not root.is_dir() or root.is_relative_to(STORE):
		raise ValueError("Expected a project directory outside snapshot storage.")

	def fail(error: OSError) -> None:
		raise error

	for folder, dirs, names in os.walk(root, onerror=fail):
		base: Path = Path(folder)
		dirs[:] = [name for name in dirs if name not in (".git", ".svn", "node_modules", ".venv", "__pycache__") and base / name != STORE and (base / name).resolve() == base / name]
		for name in names:
			if stop.is_set():
				raise Cancelled("Stopped.")
			file: Path = base / name
			if file.relative_to(root).match(pattern) and not file.is_symlink() and file.resolve() == file and file.is_file():
				yield file

def capture(paths: Iterator[Path] | list[Path]) -> State:
	result: State = {}
	total: int = 0
	for file in paths:
		if not file.is_absolute() or file.resolve() != file or file.is_symlink() or file.is_relative_to(STORE):
			raise ValueError(f"Unsafe snapshot path: {file}")
		if len(result) >= 5000:
			raise ValueError("Limit of 5000 files exceeded. Narrow the scope.")
		if not file.exists():
			result[file] = None
			continue
		if not file.is_file():
			raise ValueError(f"Expected a regular file: {file}")
		with file.open("rb") as source:
			data: bytes = source.read(min(os.fstat(source.fileno()).st_size, LIMIT - total) + 1)
		total += len(data)
		if total > LIMIT:
			raise ValueError("Snapshot exceeds 64 MiB. Narrow the scope.")
		result[file] = data
	return result

def database(session: str) -> sqlite3.Connection:
	STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
	if STORE.resolve() != STORE:
		raise ValueError("Snapshot storage cannot be linked.")
	file: Path = STORE / (hashlib.sha256(session.encode()).hexdigest() + ".sqlite")
	if file.is_symlink():
		raise ValueError("Snapshot database cannot be linked.")
	db: sqlite3.Connection = sqlite3.connect(file)
	db.executescript("""
		CREATE TABLE IF NOT EXISTS history(id TEXT PRIMARY KEY, kind TEXT, root TEXT);
		CREATE TABLE IF NOT EXISTS files(id TEXT, path TEXT, data BLOB, mode INTEGER, digest BLOB, PRIMARY KEY(id,path));
	""")
	return db

def save(state: State, session: str, root: Path | None = None) -> str:
	key: str = uuid4().hex
	with closing(database(session)) as db, db:
		db.execute("INSERT INTO history VALUES(?,?,?)", (key, "manual" if root else "pending", str(root or "")))
		for file, data in state.items():
			mode: int | None = stat.S_IMODE(file.stat().st_mode) if data is not None else None
			db.execute("INSERT INTO files VALUES(?,?,?,?,NULL)", (key, str(file), data, mode))
		db.execute("DELETE FROM history WHERE rowid NOT IN (SELECT rowid FROM history ORDER BY rowid DESC LIMIT 30)")
		db.execute("DELETE FROM files WHERE id NOT IN (SELECT id FROM history)")
	return key

@contextmanager
def recordEdit(paths: list[Path], session: str, expected: State | None = None) -> Iterator[str]:
	before: State = capture(paths)
	if expected is not None and expected != before:
		raise ValueError("Files changed during review. Request a fresh preview.")
	key: str = save(before, session)
	try:
		yield key
	except BaseException:
		if capture(paths) != before:
			raise ValueError(f"Edit interrupted. Recover with snapshot {key}.")
		raise

	after: State = capture(paths)
	with closing(database(session)) as db, db:
		for file, data in after.items():
			digest: bytes | None = hashlib.sha256(data).digest() if data is not None else None
			db.execute("UPDATE files SET digest=? WHERE id=? AND path=?", (digest, key, str(file)))
		db.execute("UPDATE history SET kind=? WHERE id=?", ("edit" if after != before else "unchanged", key))

def preview(before: State, after: State) -> str:
	parts: list[str] = []
	size: int = 0
	for file, data in after.items():
		old: bytes | None = before[file]
		if old == data:
			continue
		parts.append(f"{file} ({'create' if old is None else 'delete' if data is None else 'modify'})")
		size += len(parts[-1])
		try:
			left: str = (old or b"").decode("utf-8")
			right: str = (data or b"").decode("utf-8")
			if "\0" in left or "\0" in right:
				raise ValueError()
			if len(left) + len(right) > 4000000:
				raise ValueError()
		except ValueError:
			for value in (old, data):
				parts.append("Absent" if value is None else f"{len(value)} bytes, SHA256 {hashlib.sha256(value).hexdigest()}")
			size += 200
			continue

		for line in difflib.unified_diff(left.split("\n"), right.split("\n"), "before", "after", lineterm=""):
			parts.append(line)
			size += len(line) + 1
			if size > 100000:
				raise ValueError("Preview exceeds 100000 characters. Narrow the scope.")
	if size > 100000:
		raise ValueError("Preview exceeds 100000 characters. Narrow the scope.")
	return "\n".join(parts)

def apply(name: str, args: dict, stop: threading.Event, snapshots: dict[Path, bytes], before: State, after: State, modes: dict[Path, int] | None = None) -> str:
	if sum(len(value) for value in after.values() if value is not None) > LIMIT:
		raise ValueError("Result exceeds 64 MiB. Narrow the scope.")
	for file, data in after.items():
		if data is not None and not file.parent.is_dir():
			raise ValueError(f"Recreate the missing parent directory before restoring: {file.parent}")
	detail: str = preview(before, after)
	if not detail:
		return "No changes."
	if stop.is_set() or not args["_approve"](name, detail) or stop.is_set():
		raise Cancelled("Stopped or preview declined.")

	from .._git import beforeEdit

	checkpointInfo: str = beforeEdit(list(before), args["_approve"], stop)
	with recordEdit(list(before), args.get("_session", ""), before) as key:
		for file, data in after.items():
			if data == before[file]:
				continue
			if stop.is_set() or capture([file])[file] != before[file]:
				raise Cancelled(f"Stopped or file changed: {file}")
			snapshots.pop(file, None)
			if data is None:
				file.unlink()
				continue

			mode: int = modes[file] if modes else stat.S_IMODE(file.stat().st_mode)
			with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as output:
				tmp: Path = Path(output.name)
				try:
					output.write(data)
					output.close()
					os.chmod(tmp, mode & 0o777)
					if stop.is_set() or capture([file])[file] != before[file]:
						raise Cancelled(f"Stopped or file changed: {file}")
					if before[file] is None:
						os.link(tmp, file)
					else:
						os.replace(tmp, file)
					args.setdefault("_changed", []).append(file)
				finally:
					output.close()
					tmp.unlink(missing_ok=True)
	return f"Snapshot {key}{checkpointInfo}\n{detail}"
