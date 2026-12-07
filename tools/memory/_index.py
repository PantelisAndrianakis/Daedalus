import ast
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

from ..coding_tools import Cancelled

SOURCE: set[str] = set(".py .java .kt .js .ts .tsx .jsx .c .cpp .cs .h .hpp .rs .go .rb .php .sql .md .txt .css .html .swift .lua .sh .ps1 .xml".split())

def database() -> sqlite3.Connection:
	folder: Path = Path.home() / ".daedalus" / "index"
	folder.mkdir(mode=0o700, parents=True, exist_ok=True)
	file: Path = folder / "projects.sqlite3"
	if file.resolve() != file or file.is_symlink():
		raise ValueError("Use a local index folder without links.")
	db: sqlite3.Connection = sqlite3.connect(file, timeout=5)
	db.execute("CREATE TABLE IF NOT EXISTS files(root TEXT, file TEXT, stamp TEXT, summary TEXT, PRIMARY KEY(root,file))")
	return db

def describe(path: Path, text: str) -> str:
	lines: list[str] = text.splitlines()
	info: list[str] = [f"{len(lines)} lines"]
	if path.suffix.lower() in (".py", ".java"):
		from .._symbols import _index
		if path.suffix.lower() == ".py":
			try:
				doc: str = ast.get_docstring(ast.parse(text)) or ""
				if doc:
					info.append(doc.splitlines()[0][:240])
			except SyntaxError:
				pass
		for entry in _index(path, text):
			if entry.kind in ("use", "call", "variable", "field"):
				continue
			info.append(f"{entry.start} {entry.kind} {entry.owner + '.' if entry.owner else ''}{entry.name}")
			if len(info) >= 60:
				break
	else:
		for number, line in enumerate(lines, 1):
			if re.match(r"^\s*(?:#{1,5} |// |/\*\*|(?:export |public |private |async |static )*(?:function|class|interface|struct|enum|fn|def|func|namespace)\s)", line):
				info.append(f"{number} {line.strip()[:120]}")
			if len(info) >= 24:
				break
		if len(info) == 1:
			info.append(" ".join(text[:500].split()))

	return "\n".join(info)[:3500]

def refresh(root: Path, stop: threading.Event) -> tuple[dict[str, str], str]:
	if not root.is_dir():
		raise ValueError("Expected a project folder.")

	key: str = os.path.normcase(str(root))
	found: dict[str, str] = {}
	changed: int = 0
	skipped: int = 0
	deadline: float = time.monotonic() + 25
	with closing(database()) as db, db:
		previous: dict = {file: (stamp, summary) for file, stamp, summary in db.execute("SELECT file,stamp,summary FROM files WHERE root=?", (key,))}
		for folder, dirs, names in os.walk(root):
			base: Path = Path(folder)
			dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__", "build", "target", "dist", "venv") and (base / d).resolve() == base / d)
			for name in sorted(names):
				if stop.is_set():
					raise Cancelled("Indexing stopped.")
				if len(found) >= 5000 or time.monotonic() > deadline:
					return found, "Partial index. Limit of 5000 files or 25 seconds reached."

				file: Path = base / name
				if file.suffix.lower() not in SOURCE or name.startswith("."):
					continue
				try:
					if file.is_symlink() or file.resolve() != file or not file.is_file():
						continue
					stat: os.stat_result = file.stat()
					if stat.st_size > 1000000:
						skipped += 1
						continue
					relative: str = file.relative_to(root).as_posix()
					stamp: str = f"{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}"
					old: tuple | None = previous.pop(relative, None)
					if old and old[0] == stamp:
						found[relative] = old[1]
						continue
					text: str = file.read_text(encoding="utf-8-sig")
					if "\x00" in text:
						skipped += 1
						continue
					found[relative] = describe(file, text)
					db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?)", (key, relative, stamp, found[relative]))
					changed += 1
				except (OSError, UnicodeError, ValueError, RecursionError):
					skipped += 1

		for stale in previous:
			db.execute("DELETE FROM files WHERE root=? AND file=?", (key, stale))

	return found, f"{len(found)} indexed, {changed} updated, {len(previous)} removed, {skipped} skipped."
