import threading
from pathlib import Path

from .._jobs import start

NAME: str = "run_background"
DESCRIPTION: str = "Start a non-interactive {shell} command with your account permissions, including network and other folders. Returns a task ID."
PARAMETERS: dict = {
	"path": ("string?", "Absolute project folder. Defaults to the selected working folder or temporary storage. Drive roots use chat temporary storage."),
	"command": ("string", "{shell} command"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	return start(args["_session"], path, args["command"], args.get("_sandbox", ""))
