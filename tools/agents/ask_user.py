import json
import threading
from pathlib import Path

NAME: str = "ask_user"
DESCRIPTION: str = "Ask the user a multiple-choice question when their decision is needed. Wait for their answer. Never request secrets or use this as tool approval."
PARAMETERS: dict = {
	"question": ("string", "Question to display"),
	"options": ("string", "One distinct choice per line, at least two"),
	"multiple": ("boolean?", "Allow several answers, default false"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	options: list[str] = [item.strip() for item in args["options"].splitlines() if item.strip()]
	if not args["question"].strip() or len(set(options)) < 2 or len(set(options)) != len(options):
		raise ValueError("Provide a question and at least two distinct choices on separate lines.")
	answers: list[str] = args["_service"](args["question"], options, args.get("multiple", False))
	return json.dumps({"answers": answers}, ensure_ascii=False)
