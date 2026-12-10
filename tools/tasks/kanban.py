import threading
from pathlib import Path

from .. import _board

NAME: str = "kanban"
DESCRIPTION: str = "The project's task board: cards in the columns todo, doing, blocked, review and done, each with an owner and comments. Use it to plan work in steps, to show the user where each piece stands, and for agents to claim cards and report on them. It shares its tasks with task_list."
PARAMETERS: dict = {
	"path": ("string", "Absolute project directory"),
	"action": ("string", "show, add, move, comment, assign or remove"),
	"title": ("string?", "Card title for add"),
	"id": ("integer?", "Card number for move, comment, assign and remove"),
	"column": ("string?", "For move: todo, doing, blocked, review or done"),
	"text": ("string?", "The comment for comment; optional with move, for example why a card is blocked"),
	"owner": ("string?", "For assign: who works on the card, for example an agent name. Empty clears it"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	if not path.is_dir():
		raise ValueError("Choose an existing project directory.")
	action: str = args["action"]
	if action == "add":
		_board.add(path, args.get("title", ""))
	elif action == "move":
		if not args.get("column"):
			raise ValueError("Give the column to move the card to.")
		_board.change(path, args.get("id"), column=args["column"], note=args.get("text", ""))
	elif action == "comment":
		if not args.get("text", "").strip():
			raise ValueError("Give the comment text.")
		_board.change(path, args.get("id"), note=args["text"])
	elif action == "assign":
		_board.change(path, args.get("id"), owner=args.get("owner", ""))
	elif action == "remove":
		_board.change(path, args.get("id"), remove=True)
	elif action != "show":
		raise ValueError("Unknown action. Use show, add, move, comment, assign or remove.")
	return _board.show(path)
