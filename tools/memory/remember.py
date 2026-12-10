import threading
from pathlib import Path

NAME: str = "remember"
DESCRIPTION: str = "Save a lasting fact about this project, such as a build command, convention or user correction. It is sent with later requests in this project. Set everywhere for a fact about the user that holds in every project, such as how they want answers written. Set forget to remove a saved fact by its exact wording."
PARAMETERS: dict = {
	"fact": ("string", "One self-contained sentence, 8 to 240 characters"),
	"forget": ("boolean?", "Remove this exact fact instead of saving it"),
	"everywhere": ("boolean?", "The fact is about the user and holds in every project"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	save = args["_services"].get("remember")
	if save is None:
		raise ValueError("Memory is switched off in Settings.")
	return save(args["fact"], args.get("forget", False), args.get("everywhere", False))
