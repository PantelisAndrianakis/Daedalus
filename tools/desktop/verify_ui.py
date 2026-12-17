import threading
from pathlib import Path
import json

NAME: str = "verify_ui"
DESCRIPTION: str = "Verify a visible control against exact expected properties. Returns matched and evidence."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"name": ("string?", "Exact accessible name"),
	"id": ("string?", "Automation ID"),
	"type": ("string?", "Control type"),
	"value": ("string?", "Exact field value"),
	"required": ("boolean?", "Stop the chain if the control is absent"),
	"enabled": ("boolean?", "Expected enabled state"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import uiautomation as auto

	with auto.UIAutomationInitializerInThread():
		item: dict | None = args["_desktop"].match(args, stop)
	if args.get("required") and not item:
		raise ValueError("Expected control was not found. Remaining commands stopped.")
	return json.dumps({"matched": item is not None, "control": item}, ensure_ascii=False)
