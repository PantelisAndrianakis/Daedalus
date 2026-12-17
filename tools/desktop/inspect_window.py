import threading
from pathlib import Path
import json

NAME: str = "inspect_window"
DESCRIPTION: str = "Inspect visible accessible controls and client-area centers. Use offset for more."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"offset": ("integer?", "Controls to skip"),
	"names_only": ("boolean?", "List visible names without field values or coordinates"),
	"hide": ("boolean?", "Clear numbered selections"),
	"numbers": ("boolean?", "Show temporary numbers for visible controls"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import uiautomation as auto

	if args.get("hide"):
		args["_desktop"].numbered = None
		return "Numbers cleared."
	offset: int = args.get("offset", 0)
	if offset < 0:
		raise ValueError("Offset must be nonnegative.")
	lines: list[str] = []
	namesOnly: bool = args.get("names_only", False)
	with auto.UIAutomationInitializerInThread():
		if args.get("numbers"):
			from .._numbers import numbered
			grant = args["_desktop"]
			return numbered(grant, args, stop, args.get("window", grant.target))
		for index, (control, item) in enumerate(args["_desktop"].controls(args, stop)):
			if index < offset:
				continue
			if namesOnly:
				name: str = " ".join(item["name"].split()).replace("`", "'")
				if not name or item["x"] < 0 or item["y"] < 0:
					continue
				lines.append(f"- `{name[:100]}`")
			else:
				lines.append(json.dumps(item, ensure_ascii=False))
			if len(lines) == 15:
				if not namesOnly:
					lines.append(f"Continue at offset {index + 1}.")
				break
	if namesOnly:
		if not lines:
			return "No named controls found."
		return "Window controls (up to 15)\n" + "\n".join(lines)
	return "\n".join(lines) or "No visible controls on this page."
