import threading
import time
from pathlib import Path

NAME: str = "close_window"
DESCRIPTION: str = "Only when the user requests it, close the specified window and verify closure. Never force quit or dismiss save prompts."
PARAMETERS: dict = {
	"window": ("string", "Exact window ID from list_windows or screenshot"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import win32con
	import win32gui

	grant = args["_desktop"]
	hwnd: int = grant.window(args, stop)
	win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
	deadline: float = time.monotonic() + 3
	while win32gui.IsWindow(hwnd):
		grant.check(stop)
		if time.monotonic() >= deadline:
			raise ValueError("Window still exists. Check for a save prompt or cancellation. Do not force quit.")
		stop.wait(0.05)
	return f"Verified window {args['window']} closed."
