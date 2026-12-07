import threading
from pathlib import Path

NAME: str = "notify"
DESCRIPTION: str = "Show a desktop notification so the user sees it while away, for example when long work finishes or needs their input. Use sparingly."
PARAMETERS: dict = {
	"message": ("string", "What happened, in one short sentence"),
	"title": ("string?", "Short heading, default Daedalus"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	from .._notify import send

	send(args.get("title", "Daedalus"), args["message"])
	return "Notification shown."
