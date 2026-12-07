import threading
from pathlib import Path

NAME: str = "scroll"
DESCRIPTION: str = "Scroll at a client-area point or the center. Positive steps scroll up."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"x": ("integer?", "X from screenshot left"),
	"y": ("integer?", "Y from screenshot top"),
	"steps": ("integer", "Signed wheel steps, up to 30"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import win32api

	steps: int = args["steps"]
	if not 1 <= abs(steps) <= 30:
		raise ValueError("Choose 1 to 30 wheel steps.")
	grant = args["_desktop"]
	point: tuple = grant.point(args, stop)
	win32api.SetCursorPos(point)
	grant.window(args, stop, True)
	if win32api.GetCursorPos() != point:
		raise ValueError("Pointer moved.")
	win32api.mouse_event(0x800, 0, 0, steps * 120)
	return "Scroll sent."
