import threading
from pathlib import Path
import time

NAME: str = "wait"
DESCRIPTION: str = "Wait without busy polling. Respects pause and Stop."
PARAMETERS: dict = {
	"seconds": ("integer", "1 to 3600 seconds"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	goal = args["_goal"]
	seconds: int = args["seconds"]
	if not 1 <= seconds <= 3600:
		raise ValueError("Wait for 1 to 3600 seconds.")
	deadline: float = time.monotonic() + seconds
	while time.monotonic() < deadline:
		goal.gate()
		stop.wait(max(0, min(0.1, deadline - time.monotonic())))
	goal.gate()
	return f"Waited {seconds} seconds."
