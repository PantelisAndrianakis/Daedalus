"""The task board of a project: cards in columns, with an owner and comments. It lives in the table task_list uses (~/.daedalus/tasks.sqlite3), so the board and the plain task list show the same work."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

DB: Path = Path.home() / ".daedalus" / "tasks.sqlite3"
COLUMNS: tuple[str, ...] = ("todo", "doing", "blocked", "review", "done")
NOTES_LIMIT: int = 4000

def connect() -> sqlite3.Connection:
	DB.parent.mkdir(mode=0o700, exist_ok=True)
	db: sqlite3.Connection = sqlite3.connect(DB)
	db.execute("CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, title TEXT, done INTEGER DEFAULT 0)")
	# A database made before the board has the task_list columns only.
	present: set[str] = {row[1] for row in db.execute("PRAGMA table_info(tasks)")}
	for column in ("status", "owner", "notes"):
		if column not in present:
			db.execute(f"ALTER TABLE tasks ADD COLUMN {column} TEXT DEFAULT ''")
	return db

def key(path: Path) -> str:
	return os.path.normcase(str(path))

def cards(path: Path) -> list[dict]:
	"""Every card of the project, oldest first. Done is the task_list flag, so a task completed there shows as done here."""
	with closing(connect()) as db, db:
		return [{"id": number, "title": title, "column": "done" if done else status if status in COLUMNS[:-1] else "todo", "owner": owner or "", "notes": notes or ""} for number, title, done, status, owner, notes in db.execute("SELECT id,title,done,status,owner,notes FROM tasks WHERE project=? ORDER BY id", (key(path),))]

def add(path: Path, title: str) -> int:
	title = " ".join(title.split())
	if not 1 <= len(title) <= 200:
		raise ValueError("Give the card a title of up to 200 characters.")
	with closing(connect()) as db, db:
		return db.execute("INSERT INTO tasks(project,title,status) VALUES (?,?,'todo')", (key(path), title)).lastrowid

def change(path: Path, number: int | None, column: str = "", owner: str | None = None, note: str = "", remove: bool = False) -> dict:
	"""Move a card, set its owner, add a comment or remove it; returns the card as it is afterwards."""
	if column and column not in COLUMNS:
		raise ValueError("The columns are: " + ", ".join(COLUMNS))
	with closing(connect()) as db, db:
		row: tuple | None = db.execute("SELECT title,done,status,owner,notes FROM tasks WHERE project=? AND id=?", (key(path), number)).fetchone()
		if row is None:
			raise ValueError("No card of this project has that number.")
		title, done, status, holder, notes = row
		if remove:
			db.execute("DELETE FROM tasks WHERE id=?", (number,))
			return {"id": number, "title": title, "column": "removed", "owner": holder or "", "notes": notes or ""}
		if column:
			done, status = column == "done", "" if column == "done" else column
		if owner is not None:
			holder = " ".join(owner.split())[:60]
		if note.strip():
			# Newest last; the oldest comments go when the card is full.
			notes = ((notes or "") + "- " + " ".join(note.split())[:500] + "\n")[-NOTES_LIMIT:]
		db.execute("UPDATE tasks SET done=?,status=?,owner=?,notes=? WHERE id=?", (done, status, holder, notes, number))
	return {"id": number, "title": title, "column": "done" if done else status if status in COLUMNS[:-1] else "todo", "owner": holder or "", "notes": notes or ""}

def show(path: Path) -> str:
	"""The board as text: each column with its cards, owners and latest comment."""
	found: list[dict] = cards(path)
	lines: list[str] = []
	for column in COLUMNS:
		held: list[dict] = [card for card in found if card["column"] == column]
		lines.append(f"{column.upper()} ({len(held)})")
		for card in held:
			comments: list[str] = card["notes"].strip().splitlines()
			lines.append(f"  {card['id']}. {card['title']}" + (f" [{card['owner']}]" if card["owner"] else "") + (f" {comments[-1]}" + (f" (+{len(comments) - 1} earlier)" if len(comments) > 1 else "") if comments else ""))
	return "\n".join(lines)

if __name__ == "__main__":
	import tempfile

	DB = Path(tempfile.mkdtemp(), "tasks.sqlite3")
	project: Path = Path("C:/Work/Example")
	# A database from before the board: the old table and one finished task.
	with closing(sqlite3.connect(DB)) as old, old:
		old.execute("CREATE TABLE tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, title TEXT, done INTEGER DEFAULT 0)")
		old.execute("INSERT INTO tasks(project,title,done) VALUES (?,?,1)", (key(project), "Old finished task"))
		old.execute("INSERT INTO tasks(project,title) VALUES (?,?)", (key(project), "Old open task"))
	assert [(card["title"], card["column"]) for card in cards(project)] == [("Old finished task", "done"), ("Old open task", "todo")]
	number: int = add(project, "  Fix   the parser ")
	assert change(project, number, column="doing", owner="worker 1", note="started")["column"] == "doing"
	assert change(project, number, column="blocked", note="needs the schema")["notes"] == "- started\n- needs the schema\n"
	assert "BLOCKED (1)" in show(project) and "Fix the parser [worker 1] - needs the schema (+1 earlier)" in show(project)
	assert change(project, number, column="done")["column"] == "done" and change(project, 2, column="todo")["column"] == "todo"
	# The plain list sees the same state through its own flag.
	with closing(sqlite3.connect(DB)) as plain:
		assert plain.execute("SELECT done FROM tasks WHERE id=?", (number,)).fetchone()[0] == 1
	assert cards(Path("C:/Other")) == [] and change(project, number, remove=True)["column"] == "removed" and len(cards(project)) == 2
	for arguments in (dict(number=99, column="doing"), dict(number=1, column="later")):
		try:
			change(project, **arguments)
		except ValueError:
			continue
		raise AssertionError(arguments)
	print("board ok")
