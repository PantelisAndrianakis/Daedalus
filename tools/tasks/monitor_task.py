import re
import threading
from pathlib import Path

from .._jobs import watchTask

NAME: str = "monitor_task"
DESCRIPTION: str = "Wait until a background task prints a line matching a regular expression, exits or the time runs out, instead of polling task_output. Respects pause and Stop."
PARAMETERS: dict = {
	"task_id": ("string", "ID returned by run_background"),
	"pattern": ("string?", "Regular expression matched against each new output line; omit to wait for exit"),
	"seconds": ("integer?", "Seconds to wait, default 600"),
	"from_start": ("boolean?", "Also scan output printed before this call"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	seconds: int = args.get("seconds", 600)
	if seconds < 1:
		raise ValueError("Wait for 1 second or more.")
	pattern: re.Pattern[str] | None = None
	if "pattern" in args:
		try:
			pattern = re.compile(args["pattern"])
		except re.error as error:
			raise ValueError(f"Invalid pattern: {error}") from None
	goal = args.get("_goal")
	return watchTask(args["_session"], args["task_id"], pattern, seconds, args.get("from_start", False), stop, goal.gate if goal is not None else None)
