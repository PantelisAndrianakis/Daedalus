import threading
from pathlib import Path

NAME: str = "hold_key"
DESCRIPTION: str = "Hold one key in the approved game window and release it even on cancellation."
PARAMETERS: dict = {
	"window": ("string?", "Approved window ID, required in Full control"),
	"key": ("string", "Letter, digit, arrow name, space, enter, esc, shift or tab"),
	"ms": ("integer", "Duration in milliseconds, 1 to 10000"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import json
	from ._input import sequence

	args["steps"] = json.dumps([{"action": "key", "key": args["key"], "ms": args["ms"]}])
	return sequence(args, stop)
