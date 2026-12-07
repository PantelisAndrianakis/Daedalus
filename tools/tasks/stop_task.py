import threading
from pathlib import Path

from .._jobs import inspectTask

NAME: str = "stop_task"
DESCRIPTION: str = "Stop a background command and its process tree."
PARAMETERS: dict = {
	"task_id": ("string", "ID returned by run_background"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return inspectTask(args["_session"], args["task_id"], True)
