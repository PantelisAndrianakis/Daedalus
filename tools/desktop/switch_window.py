import threading
from pathlib import Path

NAME: str = "switch_window"
DESCRIPTION: str = "Focus a window by title. Requires Desktop Full control and a unique exact or partial title."
PARAMETERS: dict = {
	"cycle": ("boolean?", "Switch to the previous foreground app"),
	"title": ("string", "Window title or a distinctive part of it"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import win32gui
	from .._desktop import windows

	grant = args["_desktop"]
	if grant.target:
		raise ValueError("Switching windows requires Desktop Full control.")
	if args.get("cycle"):
		from .._desktop import activeWindow
		from . import press_key
		before: str = activeWindow()
		press_key.run(path, {"key": "Alt+Tab", "_desktop": grant, "window": before, "_foreground": True}, stop, snapshots)
		stop.wait(0.35)
		after: str = activeWindow()
		if not after or after == before or after not in windows():
			raise ValueError("No verified application switch.")
		grant.window({"window": after}, stop, True)
		if "_followWindow" in args:
			args["_followWindow"]["window"] = after
		return "Switched apps."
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
