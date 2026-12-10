import threading
from pathlib import Path

from .. import _remote
from ..coding_tools import Cancelled

NAME: str = "run_remote"
DESCRIPTION: str = "Run one non-interactive shell command on a remote terminal the user set up in Settings: another machine over SSH, a Docker container or a WSL distribution. The command runs in that system's sh, not on this computer; file tools still act on this computer."
PARAMETERS: dict = {
	"target": ("string", "Name of the remote terminal, as listed in the system prompt"),
	"command": ("string", "POSIX shell command"),
}

def run(path: Path | None, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	remotes: dict = args["_services"].get("remotes") or {}
	if args["target"] not in remotes:
		raise ValueError("No remote terminal has that name. " + ("Set up: " + ", ".join(remotes) if remotes else "The user adds them in Settings, Server, Remote terminals."))
	try:
		return _remote.run(remotes[args["target"]], args["command"], stop)
	except ValueError as error:
		if stop.is_set():
			raise Cancelled("Command stopped.") from None
		raise error
