import threading
from pathlib import Path

from .run_command import run as runCommand

NAME: str = "run_sandboxed"
DESCRIPTION: str = "Run one non-interactive {shell} command that can write only inside the project folder and chat temporary storage. Reading other files and the network still work. Prefer it for tests, builds and scripts you have not read. Package installs that write caches elsewhere fail here."
PARAMETERS: dict = {
	"path": ("string?", "Absolute project folder, the only folder the command may change. Defaults to the selected working folder or temporary storage."),
	"command": ("string", "{shell} command"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	# The dispatcher sets _sandbox for this tool, so run_command does the sandboxing.
	return runCommand(path, args, stop, snapshots)
