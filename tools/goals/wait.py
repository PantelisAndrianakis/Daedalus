import threading
from pathlib import Path
import time

NAME: str = "wait"
DESCRIPTION: str = "Wait without busy polling. Respects pause and Stop."
PARAMETERS: dict = {
	"seconds": ("integer", "Seconds to wait"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	goal = args["_goal"]
	seconds: int = args["seconds"]
	if seconds < 1:
		raise ValueError("Wait for 1 second or more.")
	deadline: float = time.monotonic() + seconds
	while time.monotonic() < deadline:
		goal.gate()
		stop.wait(max(0, min(0.1, deadline - time.monotonic())))
	goal.gate()
	return f"Waited {seconds} seconds."
