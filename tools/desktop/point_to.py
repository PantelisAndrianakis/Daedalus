import threading
from pathlib import Path

NAME: str = "point_to"
DESCRIPTION: str = "Show a temporary arrow and label without clicking. Supply a unique visible control name or ID, or client-area x and y from a screenshot."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"name": ("string?", "Accessible name, ignoring case"),
	"id": ("string?", "Automation ID"),
	"x": ("integer?", "Client x coordinate"),
	"y": ("integer?", "Client y coordinate"),
	"shape": ("string?", "Temporary box or line inside the approved window"),
	"right": ("integer?", "Second x coordinate"),
	"bottom": ("integer?", "Second y coordinate"),
	"relative": ("boolean?", "Use coordinates from 0 to 999 relative to the approved window"),
	"label": ("string?", "Short plain text to display"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import uiautomation as auto
	import win32con as win
	import win32gui

	grant = args["_desktop"]
	label: str = args.get("label", "")
	hwnd: int = grant.activate(args, stop)
	if args.get("shape"):
		from .._markup import overlay
		return overlay(grant, args, stop, hwnd)
	if args.get("relative"):
		_, _, width, height = win32gui.GetClientRect(hwnd)
		args.update(x=args["x"] * width // 1000, y=args["y"] * height // 1000)
	if args.get("name") or args.get("id"):
		name: str = args.get("name", "").casefold()
		match: dict | None = None
		with auto.UIAutomationInitializerInThread():
			for _, item in grant.controls(args, stop):
				if name and item["name"].casefold() != name:
					continue
				if args.get("id") and item["id"] != args["id"]:
					continue
				if match:
					raise ValueError("Multiple matches. Choose a unique control ID or coordinates.")
				match = item

		if not match:
			raise ValueError("No matching visible control.")
		args.update(x=match["x"], y=match["y"])
		label = label or match["name"]
	elif label and "x" not in args and "y" not in args:
		_, _, width, height = win32gui.GetClientRect(hwnd)
		args.update(x=width // 2, y=height // 2)
	elif "x" not in args or "y" not in args:
		raise ValueError("Specify a control or both coordinates.")

	x, y = grant.point(args, stop)
	left, top = win32gui.ClientToScreen(hwnd, (0, 0))
	_, _, width, height = win32gui.GetClientRect(hwnd)
	label = " ".join(label.split())[:40] or "Here"
	onRight: bool = x - left < width // 2
	space: int = left + width - x if onRight else x - left
	boxWidth: int = min(space, 44 + len(label) * 12)
	boxHeight: int = 32
	if boxWidth < 44 or height < boxHeight:
		raise ValueError("Window too small for a label.")
	caption: str = "◀  " + label if onRight else label + "  ▶"
	boxX: int = x if onRight else x - boxWidth
	boxY: int = max(top, min(y - boxHeight // 2, top + height - boxHeight))

	# Layered transparent windows pass mouse input through to the approved application.
	flags: int = win.WS_EX_LAYERED | win.WS_EX_TRANSPARENT | win.WS_EX_NOACTIVATE | win.WS_EX_TOOLWINDOW | win.WS_EX_TOPMOST
	style: int = win.WS_POPUP | win.WS_BORDER | win.SS_CENTERIMAGE | win.SS_NOPREFIX
	style |= win.SS_LEFT if onRight else win.SS_RIGHT
	popup: int = win32gui.CreateWindowEx(flags, "STATIC", caption, style, boxX, boxY, boxWidth, boxHeight, 0, 0, 0, None)
	try:
		grant.window(args, stop, True)
		win32gui.SetLayeredWindowAttributes(popup, 0, 245, win.LWA_ALPHA)
		win32gui.ShowWindow(popup, win.SW_SHOWNOACTIVATE)
		win32gui.UpdateWindow(popup)
		for _ in range(40):
			stop.wait(0.05)
			grant.window(args, stop, True)
			if win32gui.ClientToScreen(hwnd, (0, 0)) != (left, top) or win32gui.GetClientRect(hwnd) != (0, 0, width, height):
				raise ValueError("Window moved or resized. Label dismissed.")
	finally:
		win32gui.DestroyWindow(popup)
	return f"Pointed to {label} at ({args['x']}, {args['y']})."
