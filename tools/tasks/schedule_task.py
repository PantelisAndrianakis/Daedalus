import threading
from pathlib import Path

NAME: str = "schedule_task"
DESCRIPTION: str = "Schedule a request to be sent later or on a repeat, each run in a new chat of this project while Daedalus is open. Use when the user asks for something at a time or regularly, such as a daily summary or a check every hour. Also lists, pauses, resumes and removes scheduled tasks."
PARAMETERS: dict = {
	"action": ("string", "add, list, remove, pause or resume"),
	"prompt": ("string?", "For add: the full request to send, written to make sense on its own in a new chat"),
	"when": ("string?", "For add, one of: every 30 minutes, every 2 hours, every 3 days, daily 09:00, monday 09:00, once 2026-12-24 18:30, in 20 minutes. Local time, 24 hour clock"),
	"id": ("integer?", "The task number from list, for remove, pause and resume"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	manage = args["_services"].get("schedule")
	if manage is None:
		raise ValueError("Tasks can be scheduled from a chat only.")
	return manage(args["action"], args.get("prompt", ""), args.get("when", ""), args.get("id"))
