"""Number visible controls for one window and reject stale selections."""
import os
import subprocess
import threading
import time
from typing import Any

TYPES: set[str] = {"ButtonControl", "SplitButtonControl", "EditControl", "ComboBoxControl", "HyperlinkControl", "MenuItemControl", "TabItemControl", "CheckBoxControl", "RadioButtonControl", "check box", "menu item", "radio button", "page tab"}

def numbered(desktop: Any, args: dict, stop: threading.Event, key: str) -> Any:
	windows: bool = os.name == "nt"
	number: int = args.get("number", 0)
	previous: tuple | None = getattr(desktop, "numbered", None)
	desktop.numbered = None
	if "number" in args and (number < 1 or not previous or previous[0] != key or time.monotonic() > previous[1]):
		raise ValueError("Say show numbers again in this window.")
	if windows:
		import win32gui
		hwnd: int = desktop.window(args, stop, True)
		left, top = win32gui.ClientToScreen(hwnd, (0, 0))
		_, _, width, height = win32gui.GetClientRect(hwnd)
		controls = desktop.controls(args, stop)
	else:
		desktop.guard()
		left, top, width, height = desktop.frame.rect()
		controls = desktop.controls()

	rows: list[tuple] = []
	nodes: list = []
	for node, item in controls:
		if not item["enabled"] or item["type"] not in TYPES:
			continue
		x: int = item["x"]
		y: int = item["y"]
		if not (0 <= x < width and 0 <= y < height):
			continue
		if any(abs(row[4] - x) < 32 and abs(row[5] - y) < 26 for row in rows):
			continue
		identifier: tuple = tuple(node.GetRuntimeId()) if windows else node.address
		rows.append((identifier, item["name"], item["type"], item["id"], x, y))
		nodes.append(node)
		if len(rows) == 48:
			break
	if number:
		if previous[2] != rows or number > len(rows):
			raise ValueError("Control layout changed or number unavailable. Say show numbers again.")
		args.update(x=rows[number - 1][4], y=rows[number - 1][5])
		return nodes[number - 1]
	if not rows:
		raise ValueError("No visible interactive controls to number.")

	lines: list[str] = []
	for index, (_, label, role, _, x, y) in enumerate(rows, 1):
		lines.append(f"{index}. {' '.join(label.split())[:80] or role}")
	desktop.numbered = (key, time.monotonic() + 20, rows)
	if windows or not desktop.input.wayland:
		threading.Thread(target=badges, args=(desktop, desktop.numbered, left, top, stop), daemon=True).start()
	return "Say click and a number within 20 seconds.\n" + "\n".join(lines)

def badges(desktop: Any, selection: tuple, left: int, top: int, stop: threading.Event) -> None:
	windows: bool = os.name == "nt"
	key, deadline, rows = selection
	if windows:
		import win32gui
		import win32con as win
		hwnd: int = int(key.split(":")[-1])
	popups: list = []
	root: Any = None
	try:
		if not windows:
			try:
				import tkinter as tk
				root = tk.Tk()
				root.withdraw()
			except ImportError:
				return
		for index, (_, label, role, _, x, y) in enumerate(rows, 1):
			if windows:
				flags: int = win.WS_EX_LAYERED | win.WS_EX_TRANSPARENT | win.WS_EX_NOACTIVATE | win.WS_EX_TOOLWINDOW | win.WS_EX_TOPMOST
				style: int = win.WS_POPUP | win.WS_BORDER | win.SS_CENTERIMAGE | win.SS_CENTER
				popup: int = win32gui.CreateWindowEx(flags, "STATIC", str(index), style, left + x - 14, top + y - 11, 28, 22, 0, 0, 0, None)
				popups.append(popup)
				win32gui.SetLayeredWindowAttributes(popup, 0, 245, win.LWA_ALPHA)
				win32gui.ShowWindow(popup, win.SW_SHOWNOACTIVATE)
				win32gui.UpdateWindow(popup)
			elif root:
				badge = tk.Toplevel(root)
				badge.overrideredirect(True)
				badge.attributes("-topmost", True)
				tk.Label(badge, text=str(index), bg="#202733", fg="white", padx=5).pack()
				badge.geometry(f"+{left+x}+{top+y}")
		while desktop.numbered is selection and time.monotonic() < deadline and not stop.is_set():
			if windows:
				if desktop.revoked.is_set() or win32gui.GetForegroundWindow() != hwnd or win32gui.ClientToScreen(hwnd, (0, 0)) != (left, top):
					return
			else:
				pid: str = subprocess.check_output(["xdotool", "getwindowfocus", "getwindowpid"], text=True, timeout=1, stderr=subprocess.DEVNULL).strip()
				if pid != key.partition("@")[0]:
					return
				root.update()
			stop.wait(0.05 if windows else 0.25)
	except (OSError, subprocess.SubprocessError):
		return
	finally:
		if root:
			root.destroy()
		for popup in popups:
			win32gui.DestroyWindow(popup)
