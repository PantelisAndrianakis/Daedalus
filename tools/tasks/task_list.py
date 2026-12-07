import threading
from pathlib import Path
import os
import sqlite3
from contextlib import closing

NAME: str = "task_list"
DESCRIPTION: str = "List, add, complete, reopen or remove persistent project tasks."
PARAMETERS: dict = {
	"path": ("string", "Absolute project directory"),
	"action": ("string", "list, add, complete, reopen or remove"),
	"title": ("string?", "Title for add"),
	"id": ("integer?", "Task number for updates"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if not path.is_dir():
		raise ValueError("Choose an existing project directory.")

	folder: Path = Path.home() / ".daedalus"
	folder.mkdir(mode=0o700, exist_ok=True)
	project: str = os.path.normcase(str(path))
	action: str = args["action"]
	with closing(sqlite3.connect(folder / "tasks.sqlite3")) as db, db:
		db.execute("CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, title TEXT, done INTEGER DEFAULT 0)")
		if action == "add":
			title: str = args.get("title", "").strip()
			if not 1 <= len(title) <= 300:
				raise ValueError("Provide a task title of 1 to 300 characters.")
			db.execute("INSERT INTO tasks(project,title) VALUES (?,?)", (project, title))
		elif action in ("complete", "reopen", "remove"):
			key: tuple = (project, args.get("id"))
			if action == "remove":
				cursor: sqlite3.Cursor = db.execute("DELETE FROM tasks WHERE project=? AND id=?", key)
			else:
				cursor = db.execute("UPDATE tasks SET done=? WHERE project=? AND id=?", (action == "complete", *key))
			if not cursor.rowcount:
				raise ValueError("Unknown project task.")
		elif action != "list":
			raise ValueError("Unknown task action.")

		rows: sqlite3.Cursor = db.execute("SELECT id,title,done FROM tasks WHERE project=? ORDER BY done,id DESC", (project,))
		return "\n".join(f"{number} [{'x' if done else ' '}] {title}" for number,title,done in rows) or "No tasks."
