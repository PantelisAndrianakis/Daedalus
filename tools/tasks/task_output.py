import threading
from pathlib import Path

from .._jobs import inspectTask

NAME: str = "task_output"
DESCRIPTION: str = "List tasks in this session or read the latest 6000 bytes for one task."
PARAMETERS: dict = {
	"task_id": ("string?", "ID returned by run_background"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return inspectTask(args["_session"], args.get("task_id"), False)
