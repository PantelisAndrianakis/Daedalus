import threading
from pathlib import Path

NAME: str = "subagent"
DESCRIPTION: str = "Delegate a focused project task to an isolated model context. Include absolute paths in the task."
PARAMETERS: dict = {
	"writable": ("boolean?", "Set true to delegate development edits and commands under Autonomous plus Desktop Full control. Default read-only."),
	"task": ("string", "Self-contained research question with file or folder paths"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return args.get("_worker", args["_service"])(args["task"])
