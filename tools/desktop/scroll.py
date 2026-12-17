import threading
from pathlib import Path

NAME: str = "scroll"
DESCRIPTION: str = "Scroll at a client-area point or the center. Positive steps scroll up."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"x": ("integer?", "X from screenshot left"),
	"y": ("integer?", "Y from screenshot top"),
	"steps": ("integer", "Signed wheel steps"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import win32api
	from .. import _outcome

	steps: int = args["steps"]
	if steps == 0:
		raise ValueError("Choose a nonzero number of wheel steps.")
	grant = args["_desktop"]
	grant.movePointer(args, stop)
	before: tuple = _outcome.observe(grant, args, stop)
	grant.window(args, stop, True)
	win32api.mouse_event(0x800, 0, 0, steps * 120)
	return "Scroll sent." + _outcome.verify(grant, args, stop, before)
