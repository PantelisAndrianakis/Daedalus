"""Check local evidence without keeping screenshots or sending input twice."""
import io
import os
import shutil
import subprocess
import threading
import time
from contextlib import nullcontext
from typing import Any

from tools.coding_tools import Cancelled

# Track checked, expanded and selected states without treating focus or hover as clicks.
STATE_MASK: int = (1 << 4) | (1 << 10) | (1 << 23)

def pixels(desktop: Any, args: dict, stop: threading.Event) -> bytes:
	from tools._live import capture

	try:
		from PIL import Image
	except ImportError:
		Image = None
		if not shutil.which("convert") or os.name == "nt":
			return b""
	try:
		key: str = args.get("window", desktop.target)
		if not isinstance(key, str) or not key:
			return b""
		data: bytes = capture(desktop, key, stop, True)
		if Image is None:
			options: list[str] = []
			if "x" in args and "y" in args and "steps" not in args:
				options = ["-crop", f"160x120+{max(0,args['x']-80)}+{max(0,args['y']-60)}", "+repage"]
			return subprocess.check_output(["convert", "png:-", *options, "-resize", "64x48!", "-colorspace", "gray", "-depth", "8", "gray:-"], input=data, timeout=3)
		with Image.open(io.BytesIO(data)) as image:
			if "x" in args and "y" in args and "steps" not in args:
				x: int = args["x"]
				y: int = args["y"]
				image = image.crop((max(0, x-80), max(0, y-60), min(image.width, x+80), min(image.height, y+60)))
			return image.convert("L").resize((64, 48)).tobytes()
	except (OSError, ValueError, subprocess.SubprocessError):
		return b""

def observe(desktop: Any, args: dict, stop: threading.Event) -> tuple:
	windows: bool = os.name == "nt"
	shortcut: str = args.get("key", "").casefold()
	if windows:
		import uiautomation as auto
		desktop.window(args, stop, True)
	else:
		desktop.guard()
	controlsState: set[tuple] = set()
	fields: dict[tuple, int] = {}
	target: tuple | None = None
	selection: tuple = ()
	with auto.UIAutomationInitializerInThread() if windows else nullcontext():
		controls = desktop.controls(args, stop) if windows else desktop.controls()
		for index, (node, item) in enumerate(controls):
			if index >= 1500:
				raise ValueError("Too many visible controls to verify. Narrow the target window.")
			role: str = item["type"]
			if role in ("TextControl", "label", "static", "status bar", "clock", "timer", "StatusBarControl") and not item.get("id", "").startswith("Calculator"):
				continue
			identity: tuple = (role, item.get("id"), item.get("x"), item.get("y"))
			if "value" in item:
				fields[identity] = hash(item["value"])
			if item.get("id", "").startswith("Calculator"):
				fields[identity] = hash(item.get("name"))
			if shortcut or "steps" in args:
				if shortcut and windows and node.HasKeyboardFocus:
					selection = tuple(node.GetRuntimeId())
					if role in ("EditControl", "DocumentControl", "ComboBoxControl"):
						if node.ClassName.casefold() == "edit" and node.NativeWindowHandle:
							import win32con
							import win32gui
							selection += (win32gui.SendMessageTimeout(node.NativeWindowHandle, win32con.EM_GETSEL, 0, 0, win32con.SMTO_ABORTIFHUNG, 250)[1],)
						pattern = node.GetPattern(auto.PatternId.TextPattern)
						if pattern:
							selection += tuple(hash(span.GetText(-1)) for span in pattern.GetSelection())
				if shortcut and not windows and node.state() & (1 << 12):
					selection = tuple(node.address)
					if "value" in item:
						from tools._linux import PREFIX
						interface: str = PREFIX + "Text"
						selection += (int(node.property("CaretOffset", "Text")),)
						if node.obj.GetNSelections(dbus_interface=interface, timeout=1):
							selection += tuple(node.obj.GetSelection(0, dbus_interface=interface, timeout=1))
				controlsState.add(identity)
			elif "x" in args and item.get("x") == args["x"] and item.get("y") == args.get("y"):
				state: int = 0
				if windows and role in ("CheckBoxControl", "RadioButtonControl", "TabItemControl"):
					pattern = node.GetPattern(auto.PatternId.TogglePattern)
					if pattern:
						state = int(pattern.ToggleState)
				elif not windows:
					state = node.state() & STATE_MASK
				target = (identity, item.get("enabled"), state, item.get("name"))
	image: bytes = b""
	if shortcut == "ctrl+c" and windows:
		import ctypes
		selection = (ctypes.windll.user32.GetClipboardSequenceNumber(),)
	elif "steps" in args or shortcut or target is None or args.get("_reviewed"):
		image = pixels(desktop, args, stop)
	return target, fields, controlsState, selection, image

def verify(desktop: Any, args: dict, stop: threading.Event, before: tuple) -> str:
	action: str = "Click"
	if "key" in args:
		action = "Shortcut"
	elif "steps" in args:
		action = "Scroll"
	deadline: float = time.monotonic() + 1.6
	previous: bytes = b""
	while time.monotonic() < deadline:
		if stop.wait(0.15):
			raise Cancelled("Stopped after input.")
		try:
			after: tuple = observe(desktop, args, stop)
			if args.get("key", "").casefold() == "ctrl+c" and os.name == "nt":
				if before[3] != after[3]:
					return " Clipboard sequence changed."
				continue
			if before[0] is not None and after[0] != before[0]:
				return " Target control changed."
			if len(before[1]) == 1 and before[1].keys() == after[1].keys() and before[1] != after[1]:
				return " Field value changed."
			if before[2] != after[2] or before[3] != after[3]:
				return " Window layout, selection or focus changed."
			if before[4] and after[4]:
				# Require a persistent change across two samples to reject transient redraws.
				if previous:
					changed: int = sum(1 for old, first, last in zip(before[4], previous, after[4]) if abs(old-first) > 24 and abs(old-last) > 24)
					if changed >= 100:
						return " Visible change detected. Check the result."
				previous = after[4]
		except Exception as error:
			raise Cancelled(action + " sent once. Lost access during verification. Check the result.") from error
	raise Cancelled(action + " sent once. No change detected. Stopped to avoid repeating the action.")
