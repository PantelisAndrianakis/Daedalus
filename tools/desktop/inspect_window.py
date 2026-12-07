import threading
from pathlib import Path
import json

NAME: str = "inspect_window"
DESCRIPTION: str = "Inspect visible accessible controls and client-area centers. Use offset for more."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"offset": ("integer?", "Controls to skip"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import uiautomation as auto

	offset: int = args.get("offset", 0)
	if offset < 0:
		raise ValueError("Offset must be nonnegative.")
	lines: list[str] = []
	with auto.UIAutomationInitializerInThread():
		for index, (control, item) in enumerate(args["_desktop"].controls(args, stop)):
			if index >= offset:
				lines.append(json.dumps(item, ensure_ascii=False))
			if len(lines) == 15:
				lines.append(f"Continue at offset {index + 1}.")
				break
	return "\n".join(lines) or "No visible controls on this page."
