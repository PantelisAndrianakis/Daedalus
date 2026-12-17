import threading
from pathlib import Path
import json
import time

NAME: str = "wait_for"
DESCRIPTION: str = "Wait for a window title or an accessible control to appear."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"name": ("string?", "Exact accessible name"),
	"id": ("string?", "Automation ID"),
	"type": ("string?", "Control type"),
	"value": ("string?", "Exact field value"),
	"enabled": ("boolean?", "Expected enabled state"),
	"title": ("string?", "Substring of window title instead of a control"),
	"required": ("boolean?", "Stop the chain unless a unique control appears"),
	"pause": ("boolean?", "Pause for 400 milliseconds"),
	"seconds": ("integer?", "Timeout 1 to 60, default 10"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import uiautomation as auto
	from .._desktop import windows

	grant = args["_desktop"]
	if args.get("pause"):
		stop.wait(0.4)
		grant.check(stop)
		return "Waited."
	seconds: int = args.get("seconds", 10)
	if seconds < 1:
		raise ValueError("Choose 1 second or more.")

	deadline: float = time.monotonic() + seconds
	with auto.UIAutomationInitializerInThread():
		while time.monotonic() < deadline:
			grant.check(stop)
			if args.get("title"):
				for key, title in windows().items():
					if key == args.get("window", grant.target or key) and (not grant.target or key == grant.target) and args["title"].casefold() in title.casefold():
						return json.dumps({"window": key, "title": title})
			else:
				item: dict | None = grant.match(args, stop)
				if item:
					return json.dumps(item, ensure_ascii=False)
			stop.wait(0.2)
	if args.get("required"):
		raise ValueError("Expected control did not appear. Remaining commands stopped.")
	return "Timed out without a match."
