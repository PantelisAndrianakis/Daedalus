"""Linux window identities and controls come from the desktop accessibility bus."""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import dbus
from tools import _outcome
from gi.repository import Gio, GLib

from tools._linux_input import Input
from tools._phrases import FOLDERS

PREFIX: str = "org.a11y.atspi."
ACCESS: str = PREFIX + "Accessible"
ROOT: str = "/org/a11y/atspi/accessible/root"
ACTIVE: int = 1 << 1
EDITABLE: int = 1 << 7
ENABLED: int = 1 << 8
FOCUSED: int = 1 << 12
SHOWING: int = 1 << 24
TYPES: dict[str, str] = {"button": "ButtonControl", "push button": "ButtonControl", "text": "EditControl", "entry": "EditControl", "combo box": "ComboBoxControl", "link": "HyperlinkControl"}

class Node:
	def __init__(self, bus: Any, address: tuple):
		self.bus = bus
		self.address: tuple = address
		self.obj = bus.get_object(*address, introspect=False)
		self.access = dbus.Interface(self.obj, ACCESS)

	def property(self, name: str, interface: str = "Accessible") -> Any:
		return self.obj.Get(PREFIX + interface, name, dbus_interface="org.freedesktop.DBus.Properties", timeout=1)

	def state(self) -> int:
		return int(self.access.GetState(timeout=1)[0])

	def children(self) -> Iterator["Node"]:
		for child in self.access.GetChildren(timeout=1):
			yield Node(self.bus, child)

	def role(self) -> str:
		return str(self.access.GetRoleName(timeout=1))

	def rect(self) -> tuple:
		return tuple(self.obj.GetExtents(dbus.UInt32(0), dbus_interface=PREFIX + "Component", timeout=1))

	def focus(self) -> None:
		self.obj.GrabFocus(dbus_interface=PREFIX + "Component", timeout=1)

	def invoke(self, gesture: str = "click") -> None:
		actions = dbus.Interface(self.obj, PREFIX + "Action")
		for index, action in enumerate(actions.GetActions(timeout=1)):
			names: tuple = ("click", "press", "activate", "open", "jump")
			if gesture == "right":
				names = ("show menu", "show context menu", "context menu", "right click")
			elif gesture == "double":
				names = ("double click", "double-click")
			if action[0].casefold() in names:
				if actions.DoAction(index, timeout=2):
					return
				break
		raise ValueError("The accessible control refused activation.")

class Desktop:
	def __init__(self, owner: int):
		self.owner: int = owner
		self.target: str = ""
		self.stop: threading.Event = threading.Event()
		address = dbus.SessionBus().get_object("org.a11y.Bus", "/org/a11y/bus").GetAddress(dbus_interface="org.a11y.Bus", timeout=3)
		self.bus = dbus.bus.BusConnection(address)
		self.root: Node = Node(self.bus, ("org.a11y.atspi.Registry", ROOT))
		self.registry = dbus.Interface(self.bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus", introspect=False), "org.freedesktop.DBus")

	def enable(self, target: str, stop: threading.Event) -> None:
		self.stop = stop
		self.target = target
		if target and target not in self.windows():
			raise ValueError("The selected Linux window is no longer available.")
		self.input: Input = Input(stop)

	def close(self) -> None:
		self.input.close()

	def check(self) -> None:
		self.input.poll()
		if self.stop.is_set():
			raise ValueError("Desktop Control stopped.")

	def frames(self) -> Iterator[tuple[str, Node]]:
		for app in self.root.children():
			try:
				pid: int = int(self.registry.GetConnectionUnixProcessID(app.address[0], timeout=1))
				if pid in (self.owner, os.getpid()):
					continue
				for frame in app.children():
					if frame.role() in ("frame", "dialog", "window") and frame.property("Name"):
						yield f"{pid}@{frame.address[0]}@{frame.address[1]}", frame
			except dbus.DBusException:
				continue

	def windows(self) -> dict[str, str]:
		return {key: str(frame.property("Name")) for key, frame in self.frames() if not self.target or key == self.target}

	def activeWindow(self) -> str:
		active: str = ""
		for key, frame in self.frames():
			if frame.state() & ACTIVE:
				if active:
					return ""
				active = key
		return active

	def window(self, key: str) -> Node:
		self.check()
		if not key or (self.target and key != self.target):
			raise ValueError("Choose an approved Linux window.")
		for found, frame in self.frames():
			if key == found:
				return frame
		raise ValueError("The Linux window changed. Refresh list_windows.")

	def browser(self, key: str) -> bool:
		self.window(key)
		return Path("/proc", key.partition("@")[0], "exe").resolve(strict=True).name.lower() in ("chrome", "chromium", "chromium-browser", "brave", "brave-browser", "msedge", "firefox", "firefox-bin")

	def guard(self) -> None:
		self.check()
		if not self.frame.state() & ACTIVE:
			raise ValueError("The active window changed. Input stopped.")

	def keyboardFocus(self) -> None:
		self.guard()
		if not self.input.wayland:
			self.input.focused(self.pid)

	def activate(self, key: str) -> None:
		self.frame: Node = self.window(key)
		self.pid: int = int(key.partition("@")[0])
		if self.frame.state() & ACTIVE:
			return
		pid: str = key.partition("@")[0]
		tool: str = "kdotool" if self.input.wayland else "xdotool"
		if shutil.which(tool):
			matches: list[str] = []
			ids: list[str] = subprocess.run([tool, "search", "--pid", pid], capture_output=True, text=True, timeout=3).stdout.splitlines()
			title: str = self.frame.property("Name")
			for identifier in ids:
				if subprocess.run([tool, "getwindowname", identifier], capture_output=True, text=True, timeout=2).stdout.rstrip() == title:
					matches.append(identifier)
			if len(matches) == 1:
				self.check()
				subprocess.run([tool, "windowactivate", matches[0]], timeout=3, check=True)
		else:
			self.frame.focus()
		self.stop.wait(0.2)
		self.guard()

	def walk(self, root: Node, document: bool = True) -> Iterator[tuple[Node, str, int]]:
		pending: deque = deque([root])
		for _ in range(1500):
			if not pending:
				return
			self.check()
			item: Node = pending.pop()
			role: str = item.role()
			if role in ("password text", "password"):
				continue
			state: int = item.state()
			if state & (SHOWING | FOCUSED):
				yield item, role, state
			if not document and item is not root and role in ("document web", "document frame", "embedded"):
				continue
			pending.extendleft(item.children())
		raise ValueError("Too many controls. Narrow the selection.")

	def controls(self) -> Iterator[tuple[Node, dict]]:
		left, top, _, _ = self.frame.rect()
		for node, role, state in self.walk(self.frame):
			if role in ("filler", "panel", "layered pane", "root pane"):
				continue
			x, y, width, height = node.rect()
			if width <= 0 or height <= 0:
				continue
			attrs: dict = node.access.GetAttributes(timeout=1)
			item: dict = {"name": str(node.property("Name")), "id": str(attrs.get("id") or node.address[1]), "type": TYPES.get(role, role), "enabled": bool(state & ENABLED), "x": int(x - left + width // 2), "y": int(y - top + height // 2)}
			if state & EDITABLE and role in ("text", "entry"):
				item["value"] = str(node.obj.GetText(0, 1024, dbus_interface=PREFIX + "Text", timeout=1))
			yield node, item

	def atPoint(self, x: int, y: int) -> Node:
		from tools._numbers import TYPES as interactive
		match: Node | None = None
		for node, item in self.controls():
			if item["type"] not in interactive or not item["enabled"]:
				continue
			left, top, width, height = node.rect()
			if left <= x < left + width and top <= y < top + height:
				if match:
					raise ValueError("Several controls occupy that point. Use an accessible name.")
				match = node
		if not match:
			raise ValueError("No accessible control at this point.")
		return match

	def match(self, args: dict) -> tuple[Node, dict] | None:
		expected: dict = {key: args[key] for key in ("name", "id", "type", "value", "enabled") if key in args}
		button: str = args.get("button", "").strip().casefold()
		if not button and not expected:
			raise ValueError("Name a visible control.")
		result: tuple | None = None
		for node, item in self.controls():
			if button:
				name: str = item["name"].casefold()
				if item["type"] != "ButtonControl" or not name or name not in (button, button.removeprefix("the "), button.removesuffix(" button"), button.removeprefix("the ").removesuffix(" button")):
					continue
			for key, value in expected.items():
				if key == "name":
					if item[key].casefold() != value.casefold():
						break
				elif item.get(key) != value:
					break
			else:
				if result:
					raise ValueError("Several controls matched. Specify a unique name or ID.")
				result = (node, item)
		return result

	def typeText(self, text: str) -> None:
		if not text:
			raise ValueError("Provide text to type.")
		for node, role, state in self.walk(self.frame):
			if not state & FOCUSED:
				continue
			if not state & EDITABLE or not state & ENABLED:
				raise ValueError("Focus an editable field before dictating.")
			info = dbus.Interface(node.obj, PREFIX + "Text")
			editor = dbus.Interface(node.obj, PREFIX + "EditableText")
			offset: int = node.property("CaretOffset", "Text")
			self.guard()
			if not node.state() & FOCUSED:
				raise ValueError("Field focus changed.")
			original: str = info.GetText(0, -1, timeout=1)
			end: int = offset
			if info.GetNSelections(timeout=1):
				offset, end = info.GetSelection(0, timeout=1)
				self.guard()
				if not editor.SetTextContents(original[:offset] + text + original[end:], timeout=2):
					raise ValueError("Could not replace the selection.")
			elif not editor.InsertText(int(offset), text, len(text.encode("utf-8")), timeout=2):
				raise ValueError("The focused field refused text input.")
			self.guard()
			expected: str = original[:offset] + text + original[end:]
			if expected == original or not node.state() & FOCUSED or info.GetText(0, -1, timeout=1) != expected:
				raise _outcome.Cancelled("Could not confirm inserted text. Check the field before continuing.")
			info.SetCaretOffset(int(offset) + len(text), timeout=1)
			return
		raise ValueError("Focus an editable field outside password controls.")

	def applications(self, key: str) -> tuple[int, list]:
		aliases: dict = {"notepad": ("kate", "kwrite", "text editor", "mousepad"), "calculator": ("kcalc", "calculator", "gnome calculator"), "file explorer": ("dolphin", "files"), "chrome": ("google chrome", "chromium", "chromium web browser", "brave", "firefox", "firefox web browser"), "edge": ("microsoft edge",)}
		if key == "browser":
			browser = Gio.AppInfo.get_default_for_uri_scheme("https")
			if browser:
				return 2, [browser]
		aliases["visual studio code"] = ("code", "code - oss", "vscodium")
		aliases["notes"] = ("knotes", "gnome notes", "kate")
		apps: list = Gio.AppInfo.get_all()
		for choice in (key, *aliases.get(key, ())):
			matches: list = []
			for app in apps:
				if app.should_show() and choice in (app.get_name().casefold(), app.get_display_name().casefold(), Path(app.get_executable() or "").name.casefold()):
					matches.append(app)
			if matches:
				return (2 if choice == key else 1), matches
		return 0, []

	def launch(self, args: dict, reply: dict, follow: bool) -> str:
		key: str = args["app"].strip().casefold()
		files: list = []
		if key in FOLDERS:
			directory: str = GLib.get_user_special_dir(getattr(GLib.UserDirectory, "DIRECTORY_" + FOLDERS[key])) or str(Path.home() / key.title())
			app = Gio.AppInfo.get_default_for_type("inode/directory", False)
			if not app or not Path(directory).is_dir():
				raise ValueError("The folder or default Linux file manager is unavailable.")
			files.append(Gio.File.new_for_path(directory))
		else:
			_, matches = self.applications(key)
			if len(matches) != 1:
				raise ValueError("Choose one installed application by its exact menu name.")
			app = matches[0]
		before: dict = self.windows()
		self.check()
		if not app.launch(files, None):
			raise ValueError("The desktop could not launch this app.")
		if not follow:
			return f"Requested launch of {app.get_name()}."

		executable: str | None = shutil.which(app.get_executable())
		if not executable:
			raise ValueError("Could not identify the launched executable. Remaining commands stopped.")
		deadline: float = time.monotonic() + 10
		while time.monotonic() < deadline:
			self.stop.wait(0.15)
			self.check()
			window: str = self.activeWindow()
			if not window or window in before:
				continue
			process: Path = Path("/proc", window.partition("@")[0], "exe")
			actual: Path = process.resolve()
			expected: Path = Path(executable).resolve()
			wrapper: bool = expected.name in ("google-chrome", "google-chrome-stable", "brave-browser", "firefox", "microsoft-edge") and actual.parent == expected.parent and self.browser(window)
			if actual == expected or wrapper:
				self.activate(window)
				reply["follow"]["window"] = window
				return f"Opened {app.get_name()}."
		raise ValueError("No new matching window took focus. Remaining commands stopped.")

	def execute(self, name: str, args: dict, reply: dict, follow: bool) -> str:
		self.check()
		if name == "list_windows":
			return json.dumps(self.windows(), ensure_ascii=False)
		if name in ("open_application", "switch_window") and self.target:
			raise ValueError("Opening or switching applications requires Full control.")
		if name == "open_application":
			return self.launch(args, reply, follow)
		if name == "switch_window":
			if args.get("cycle"):
				before: str = self.activeWindow()
				self.activate(before)
				self.input.key("alt+tab", self.keyboardFocus)
				self.stop.wait(0.35)
				after: str = self.activeWindow()
				if not after or before == after:
					raise ValueError("No verified application switch.")
				self.window(after)
				reply["follow"]["window"] = after
				return "Switched apps."
			title: str = args["title"].strip().casefold()
			windows: dict = self.windows()
			exact: list = [key for key, value in windows.items() if value.casefold() == title]
			matches: list = exact or [key for key, value in windows.items() if title in value.casefold()]
			if not title or len(matches) != 1:
				raise ValueError("Specify a unique open window title.")
			self.activate(matches[0])
			reply["follow"]["window"] = matches[0]
			return "Switched windows."

		key: str = args.get("window", self.target)
		self.frame = self.window(key)
		if name == "inspect_window" and args.get("hide"):
			self.numbered = None
			return "Numbers cleared."
		if name == "inspect_window" and args.get("numbers"):
			from tools._numbers import numbered
			return numbered(self, args, self.stop, key)
		if name == "inspect_window":
			offset: int = args.get("offset", 0)
			if offset < 0:
				raise ValueError("Offset must be nonnegative.")
			lines: list[str] = []
			for index, (_, item) in enumerate(self.controls()):
				if index < offset:
					continue
				if args.get("names_only"):
					if item["name"]:
						lines.append("- " + " ".join(item["name"].split())[:100])
				else:
					lines.append(json.dumps(item, ensure_ascii=False))
				if len(lines) == 15:
					break
			return "\n".join(lines) or "No visible controls on this page."

		if name == "wait_for" and args.get("pause"):
			self.stop.wait(0.4)
			self.check()
			return "Waited."
		if name in ("wait_for", "verify_ui"):
			deadline: float = time.monotonic() + min(60, max(1, args.get("seconds", 10)))
			while True:
				self.check()
				if args.get("title"):
					if args["title"].casefold() in self.frame.property("Name").casefold():
						return json.dumps({"window": key, "title": self.frame.property("Name")})
				else:
					if args.get("required"):
						self.guard()
					match = self.match(args)
					if name == "verify_ui":
						if args.get("required") and not match:
							raise ValueError("Expected control was not found. Remaining commands stopped.")
						return json.dumps({"matched": match is not None, "control": match[1] if match else None})
					if match:
						return json.dumps(match[1])
				if time.monotonic() >= deadline:
					if args.get("required"):
						raise ValueError("Expected control did not appear. Remaining commands stopped.")
					return "Timed out without a match."
				self.stop.wait(0.2)

		self.activate(key)
		if name == "type_text":
			if args.get("dictation") and not args["text"].isprintable():
				raise ValueError("Dictation requires a single line.")
			self.typeText(args["text"])
			return f"Sent {len(args['text'])} characters."
		if name == "press_key":
			shortcut: str = args["key"].lower().replace(" ", "")
			parts: list[str] = shortcut.split("+")
			if self.target and ("meta" in parts or "alt" in parts or ("ctrl" in parts and parts[-1] in ("esc", "escape"))):
				raise ValueError("System shortcuts require Full control.")
			observable: bool = shortcut not in ("ctrl+s", "ctrl+c", "alt+tab", "alt+f4", "ctrl+w", "ctrl+n", "ctrl+shift+s", "ctrl+p", "esc", "escape") and "meta" not in parts
			before: tuple = _outcome.observe(self, args, self.stop) if observable else ()
			self.input.key(shortcut, self.keyboardFocus)
			if observable:
				return "Shortcut sent." + _outcome.verify(self, args, self.stop, before)
			return "Shortcut sent. Outcome not checked."
		if name == "close_window":
			self.input.key("alt+f4", self.keyboardFocus)
			for _ in range(15):
				self.stop.wait(0.2)
				self.check()
				if key not in self.windows():
					return "Window closed."
			return "Window still exists. Check for a save prompt."
		if name == "browser_action":
			from tools._linux_browser import browserAction
			if not self.browser(key):
				raise ValueError("Choose an approved Linux browser window.")
			return browserAction(self, args)
		if name == "screenshot":
			if "record" in args or args.get("clipboard"):
				from tools._capture import export
				return export(self, args, self.stop)
			with tempfile.TemporaryDirectory() as folder:
				image: Path = Path(folder, "window.png")
				if self.input.wayland:
					if self.target:
						raise ValueError("KDE Wayland active-window screenshots require Full control.")
					command: list[str] = ["spectacle", "-a", "-b", "-n", "-o", str(image)]
				else:
					command = ["import", "-window", str(self.input.focused(self.pid)), str(image)]
				self.guard()
				subprocess.run(command, timeout=10, check=True, stdout=subprocess.DEVNULL)
				self.guard()
				reply["png"] = base64.b64encode(image.read_bytes()).decode("ascii")
			return "Window screenshot attached."

		if name not in ("point_to", "click", "scroll"):
			raise ValueError("Unsupported Linux action.")
		if args.get("_reviewed"):
			from tools._safety import describe
			if describe(self, args, self.stop, False) != args["_reviewed"]:
				raise ValueError("The reviewed click target changed.")
		control: Node | None = None
		if name == "click" and "number" in args:
			from tools._numbers import numbered
			control = numbered(self, args, self.stop, key)
		elif "name" in args or "id" in args or "button" in args:
			found = self.match(args)
			if not found:
				raise ValueError("No matching visible control.")
			control, details = found
			args.update(x=details["x"], y=details["y"])

		left, top, width, height = self.frame.rect()
		if name == "point_to" and args.get("shape"):
			from tools._markup import overlay
			return overlay(self, args, self.stop, 0)
		if name == "point_to" and args.get("relative"):
			args.update(x=args["x"] * width // 1000, y=args["y"] * height // 1000)
		if name == "point_to" and args.get("label") and "x" not in args and "y" not in args:
			args.update(x=width // 2, y=height // 2)
		if name == "click" and (args.get("cursor") or args.get("double")) and "x" not in args and "y" not in args and not self.input.wayland:
			_, pointerX, pointerY = self.input.position(self.input.focused(self.pid))
			args.update(x=pointerX - left, y=pointerY - top)
		x: int = args.get("x", width // 2 if name == "scroll" else -1)
		y: int = args.get("y", height // 2 if name == "scroll" else -1)
		if not (0 <= x < width and 0 <= y < height):
			raise ValueError("Specify a point inside the window.")
		if name == "point_to":
			import tkinter as tk
			label: str = str(args.get("label") or args.get("name") or "Here")[:60]
			popup = tk.Tk()
			try:
				popup.withdraw()
				popup.overrideredirect(True)
				popup.attributes("-topmost", True)
				tk.Label(popup, text="◀  " + label, bg="#192334", fg="#ffffff", padx=10, pady=5).pack()
				popup.geometry(f"+{left + x}+{top + y}")
				popup.deiconify()
				for _ in range(40):
					self.guard()
					popup.update()
					self.stop.wait(0.05)
			finally:
				popup.destroy()
			return f"Pointed to {label}."
		if name == "scroll":
			steps: int = args["steps"]
			if not 1 <= abs(steps) <= 100:
				raise ValueError("Choose 1 to 100 wheel steps.")
			before = _outcome.observe(self, args, self.stop)
			if self.input.wayland:
				if "x" in args or "y" in args:
					raise ValueError("Wayland scrolling uses the focused page.")
				# Use the accessible range only when the window exposes one unambiguous vertical scroll bar.
				bars: list[Node] = []
				for node, role, state in self.walk(self.frame):
					if role == "scroll bar" and state & ENABLED and state & SHOWING:
						_, _, barWidth, barHeight = node.rect()
						if barHeight > barWidth > 0:
							bars.append(node)
				if len(bars) == 1:
					bar: Node = bars[0]
					try:
						position: float = float(bar.property("CurrentValue", "Value"))
						minimum: float = float(bar.property("MinimumValue", "Value"))
						maximum: float = float(bar.property("MaximumValue", "Value"))
						increment: float = float(bar.property("MinimumIncrement", "Value"))
					except dbus.DBusException:
						increment = 0
					if increment > 0 and minimum <= position <= maximum:
						destination: float = min(maximum, max(minimum, position - 3 * steps * increment))
						if destination == position:
							raise _outcome.Cancelled("Already at the scroll limit. No input sent.")
						self.guard()
						try:
							bar.obj.Set(PREFIX + "Value", "CurrentValue", dbus.Double(destination, variant_level=1), dbus_interface="org.freedesktop.DBus.Properties", timeout=1)
							self.guard()
							if (position - float(bar.property("CurrentValue", "Value"))) * steps > 0:
								return "Verified scroll direction."
						except dbus.DBusException as error:
							if error.get_dbus_name() not in ("org.freedesktop.DBus.Error.PropertyReadOnly", "org.freedesktop.DBus.Error.UnknownProperty"):
								raise _outcome.Cancelled("Could not confirm scroll. No further input sent.") from error
						else:
							raise _outcome.Cancelled("No scroll change detected. No further input sent.")
				pages, lines = divmod(abs(steps), 3)
				if lines:
					for _, role, state in self.walk(self.frame):
						if state & FOCUSED and role in ("document web", "document frame", "scroll pane") and not state & EDITABLE:
							break
					else:
						pages += 1
						lines = 0
				for _ in range(pages):
					self.input.key("pageup" if steps > 0 else "pagedown", self.keyboardFocus)
				for _ in range(lines):
					self.input.key("up" if steps > 0 else "down", self.keyboardFocus)
			else:
				self.input.pointer(self.input.focused(self.pid), left + x, top + y, steps, self.guard)
			return "Scroll sent." + _outcome.verify(self, args, self.stop, before)

		if self.input.wayland and not control:
			control = self.atPoint(left + x, top + y)
		if args.get("expect") and self.match({"name": args["expect"]}):
			raise ValueError("Expected control already visible. No click sent.")
		before: tuple = () if args.get("expect") else _outcome.observe(self, args, self.stop)
		if control and (self.input.wayland or not args.get("double") and not args.get("right")):
			self.guard()
			if not control.state() & ENABLED:
				raise ValueError("Control is disabled.")
			gesture: str = "click"
			if args.get("right"):
				gesture = "right"
			elif args.get("double"):
				gesture = "double"
			control.invoke(gesture)
		else:
			if self.input.wayland:
				raise ValueError("Wayland requires a named accessible control for clicks.")
			for _ in range(2 if args.get("double") else 1):
				self.input.pointer(self.input.focused(self.pid), left + x, top + y, 0, self.guard, args.get("right", False))
		if args.get("expect"):
			for _ in range(10):
				self.stop.wait(0.15)
				self.guard()
				if self.match({"name": args["expect"]}):
					return "Click sent. Expected control is visible."
			raise _outcome.Cancelled("Click sent once. Expected control not found.")
		return "Click sent." + _outcome.verify(self, args, self.stop, before)
