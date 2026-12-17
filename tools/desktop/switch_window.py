import threading
from pathlib import Path

NAME: str = "switch_window"
DESCRIPTION: str = "Focus a window by title. Requires Desktop Full control and a unique exact or partial title."
PARAMETERS: dict = {
	"title": ("string", "Window title or a distinctive part of it"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import win32gui
	from .._desktop import windows

	grant = args["_desktop"]
	if grant.target:
		raise ValueError("Switching windows requires Desktop Full control.")
	key: str = args["title"].strip().casefold()
	if not key:
		raise ValueError("Name the window to switch to.")
	exact: list[str] = []
	partial: list[str] = []
	for window, label in windows().items():
		title: str = label.casefold()
		if title == key:
			exact.append(window)
		elif key in title:
			partial.append(window)

	matches: list[str] = exact or partial
	if not matches:
		raise ValueError("No open window matches that title.")
	if len(matches) != 1:
		raise ValueError("Several windows match. Say more of the window title.")

	target: dict = {"window": matches[0]}
	hwnd: int = grant.window(target, stop)
	if key not in win32gui.GetWindowText(hwnd).casefold():
		raise ValueError("The window title changed. Repeat the command.")
	grant.activate(target, stop)
	if "_followWindow" in args:
		args["_followWindow"].update(target)
	return "Switched windows."
