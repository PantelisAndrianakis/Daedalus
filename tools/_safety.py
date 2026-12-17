"""Observe pointer displacement and Escape only while desktop work is active."""
import base64
import ctypes
import hashlib
import io
import os
import subprocess
import threading
import time
from typing import Any

def reviewLevel(name: str, args: dict, mode: str) -> str:
	if name in ("list_windows", "inspect_window", "verify_ui", "wait_for"):
		return ""
	if name == "screenshot" and (args.get("clipboard") or "record" in args or args.get("visualFallback")):
		return "manual"
	if name == "click" and ("number" in args or args.get("cursor") or "x" in args or "id" in args or args.get("right") or args.get("double")):
		return "preview"
	if name == "click" and args.get("button", args.get("name", "")).casefold() not in ("next", "back", "previous", "help", "play", "pause", "mute", "unmute"):
		return "preview"
	if name == "close_window" or (name == "press_key" and args.get("key", "").casefold() in ("enter", "delete", "shift+delete", "alt+f4", "ctrl+w", "ctrl+v", "ctrl+enter", "meta+r")):
		return "manual"
	if name == "browser_action" and args.get("action") in ("search", "youtube", "navigate", "close"):
		return "manual"
	if name == "type_text" and not args.get("dictation"):
		return "manual"
	if name == "click" and args.get("expect"):
		return "preview"
	if mode == "existing":
		return ""
	if name == "click":
		return "preview"
	if name in ("type_text", "close_window", "screenshot"):
		return "manual"
	if name == "press_key":
		key: str = args["key"].casefold()
		if key not in ("left", "right", "up", "down", "pageup", "pagedown", "tab", "home", "end", "ctrl+tab", "ctrl+shift+tab", "ctrl++", "ctrl+-", "ctrl+0", "ctrl+f"):
			return "manual"
	if name == "open_application" and args.get("app", "").casefold() not in ("calculator", "notepad", "kate", "browser", "chrome", "edge", "file explorer"):
		return "manual"
	if mode == "every" or name == "open_application":
		return "voice"
	return ""

def describe(desktop: Any, args: dict, stop: threading.Event, image: bool) -> dict:
	from tools._live import capture

	key: str = args.get("window", desktop.target)
	x: int = args.get("x", -1)
	y: int = args.get("y", -1)
	label: str = ""
	identity: list = []
	if os.name == "nt":
		import uiautomation as auto
		import win32gui

		hwnd: int = desktop.window(args, stop)
		title: str = win32gui.GetWindowText(hwnd)
		_, _, width, height = win32gui.GetClientRect(hwnd)
		if "number" not in args and any(field in args for field in ("name", "button", "id")):
			button: str = args.get("button", "").casefold()
			with auto.UIAutomationInitializerInThread():
				for node, item in desktop.controls(args, stop):
					if button:
						if item["type"] not in ("ButtonControl", "SplitButtonControl"):
							continue
						candidate: str = item["name"].strip().casefold()
						if not candidate or candidate not in (button, button.removeprefix("the "), button.removesuffix(" button"), button.removeprefix("the ").removesuffix(" button")):
							continue
					elif any(item[field].casefold() != args[field].casefold() for field in ("name", "id") if field in args):
						continue
					if identity or not item["enabled"]:
						raise ValueError("Control is ambiguous or disabled.")
					identity = list(node.GetRuntimeId())
					label, x, y = item["name"], item["x"], item["y"]
			if not identity:
				raise ValueError("No matching visible control.")
		elif args.get("cursor") or (args.get("double") and x < 0):
			desktop.window(args, stop, True)
			x, y = win32gui.ScreenToClient(hwnd, win32gui.GetCursorPos())
	else:
		desktop.frame = desktop.window(key)
		title = str(desktop.frame.property("Name"))
		left, top, width, height = desktop.frame.rect()
		if "number" not in args and any(field in args for field in ("name", "button", "id")):
			match = desktop.match(args)
			if not match:
				raise ValueError("No matching visible control.")
			if not match[1]["enabled"]:
				raise ValueError("No enabled control matched.")
			node, item = match
			identity = list(node.address)
			label, x, y = item["name"], item["x"], item["y"]
		elif args.get("cursor") or (args.get("double") and x < 0):
			if desktop.input.wayland:
				raise ValueError("Use a named control on Wayland.")
			desktop.guard()
			_, px, py = desktop.input.position(desktop.input.focused(int(key.partition("@")[0])))
			x, y = px - left, py - top
	if args.get("_estimate"):
		x = x * width // 1000
		y = y * height // 1000
	if os.name != "nt" and desktop.input.wayland and not identity and "number" not in args:
		node = desktop.atPoint(left + x, top + y)
		identity = list(node.address)
		label = str(node.property("Name"))
	if "number" in args:
		saved = getattr(desktop, "numbered", None)
		if not saved or saved[0] != key or time.monotonic() > saved[1] or not 1 <= args["number"] <= len(saved[2]):
			raise ValueError("Say show numbers again.")
		runtime, label, _, _, x, y = saved[2][args["number"] - 1]
		identity = list(runtime)
	if not (0 <= x < width and 0 <= y < height):
		raise ValueError("Cannot verify the click point inside this window.")
	result: dict = {"window": key, "title": title, "label": label, "identity": identity, "x": int(x), "y": int(y), "width": int(width), "height": int(height)}
	estimate: bool = bool(args.get("_estimate") or args.get("_reviewed", {}).get("fingerprint"))
	if estimate:
		data: bytes = capture(desktop, key, stop)
		result["fingerprint"] = hashlib.sha256(data).hexdigest()
		if image:
			result["png"] = base64.b64encode(data).decode("ascii")
	elif image:
		try:
			result["png"] = base64.b64encode(capture(desktop, key, stop)).decode("ascii")
		except (OSError, ValueError, subprocess.SubprocessError):
			pass
	return result

def preview(grant: Any, args: dict, stop: threading.Event) -> dict:
	from PIL import Image, ImageDraw

	if os.name == "nt":
		result: dict = describe(grant, args, stop, True)
	else:
		backend = grant
		if grant.automatic and "@" in args.get("window", ""):
			backend = grant.linux
		result = backend.request({"op": "preview", "args": args}, stop)["target"]
	png: str = result.pop("png", "")
	if args.pop("_estimate", False) or args.pop("cursor", False) or (args.get("double") and not result["identity"]):
		args.update(x=result["x"], y=result["y"])
	args["_reviewed"] = result.copy()
	if png:
		with Image.open(io.BytesIO(base64.b64decode(png))) as frame:
			frame.thumbnail((600, 230))
			x: int = round(frame.width * result["x"] / result["width"])
			y: int = round(frame.height * result["y"] / result["height"])
			image = frame.convert("RGB")
			ImageDraw.Draw(image).ellipse((x-10, y-10, x+10, y+10), outline="#ff3045", width=3)
			result["image"] = image
	return result

class Takeover:
	def __init__(self, source: Any):
		self.source = source
		self.anchor: tuple | None = None
		self.limit: int = 10
		self.syntheticEscape: bool = False
		self.origin: tuple | None = None
		self.lastMove: float = 0
		self.lock = threading.RLock()
		if os.name != "nt" and not source.wayland:
			self.escape = source.x.XKeysymToKeycode(source.display, 0xff1b)

	def read(self) -> tuple[tuple, bool]:
		if os.name == "nt":
			import win32api
			return win32api.GetCursorPos(), bool(win32api.GetAsyncKeyState(27) & 0x8000)
		keys = (ctypes.c_ubyte * 32)()
		self.source.x.XQueryKeymap(self.source.display, keys)
		root: int = self.source.x.XDefaultRootWindow(self.source.display)
		_, x, y = self.source.position(root)
		return (x, y), bool(keys[self.escape // 8] & (1 << (self.escape % 8)))

	def arm(self, enabled: bool, limit: int) -> None:
		with self.lock:
			self.anchor = None
			if enabled:
				if os.name != "nt" and self.source.wayland:
					return
				self.limit = limit
				self.anchor = self.read()[0]
				self.origin = self.anchor
				self.lastMove = time.monotonic()

	def taken(self) -> bool:
		with self.lock:
			if self.anchor is None:
				return False
			try:
				point, escape = self.read()
			except Exception:
				return True
			if escape and not self.syntheticEscape:
				return True
			distance: int = max(abs(point[0] - self.anchor[0]), abs(point[1] - self.anchor[1]))
			if self.limit != 32 or not self.origin:
				return distance > self.limit
			if max(abs(point[0] - self.origin[0]), abs(point[1] - self.origin[1])) > 64:
				return True
			now: float = time.monotonic()
			if distance and distance <= min(16, (now - self.lastMove) * 25):
				self.lastMove = now
				self.anchor = point
				return False
			return distance > 16
