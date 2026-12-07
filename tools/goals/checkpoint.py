import threading
from pathlib import Path

NAME: str = "checkpoint"
DESCRIPTION: str = "Save concise progress and next steps for manual recovery. Exclude secrets."
PARAMETERS: dict = {
	"note": ("string", "Progress, decisions and next step"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	goal = args["_goal"]
	note: str = args["note"].strip()
	if not 1 <= len(note) <= 1500:
		raise ValueError("Provide 1 to 1500 characters.")
	goal.note = note
	goal.save(goal.snapshot())
	return "Progress recorded."
