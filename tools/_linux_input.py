"""Deliver input through X11 or a user-approved Wayland desktop portal session."""
import ctypes
import os
import secrets
import threading
import time
from typing import Any

from gi.repository import Gio, GLib

from tools._safety import Takeover

PORTAL: str = "org.freedesktop.portal.Desktop"
ROOT: str = "/org/freedesktop/portal/desktop"
REMOTE: str = "org.freedesktop.portal.RemoteDesktop"
KEYS: dict[str, int] = {
	"meta": 0xffeb, "ctrl": 0xffe3, "shift": 0xffe1, "alt": 0xffe9, "enter": 0xff0d, "tab": 0xff09, "esc": 0xff1b, "escape": 0xff1b,
	"space": 32, "backspace": 0xff08, "delete": 0xffff, "left": 0xff51, "up": 0xff52, "right": 0xff53, "down": 0xff54,
	"home": 0xff50, "end": 0xff57, "pageup": 0xff55, "pagedown": 0xff56, "insert": 0xff63,
}
for number in range(1, 13):
	KEYS[f"f{number}"] = 0xffbd + number

class Input:
	tolerance: int = 0

	def __init__(self, stop: threading.Event):
		self.stop: threading.Event = stop
		self.session: str = ""
		self.takeover: Takeover | None = None
		self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
		session: str = os.environ.get("XDG_SESSION_TYPE", "")
		wslg: bool = bool(os.environ.get("WSL_DISTRO_NAME") and not os.environ.get("XDG_CURRENT_DESKTOP"))
		self.wayland: bool = session == "wayland" or bool(session != "x11" and os.environ.get("WAYLAND_DISPLAY") and not wslg)
		if self.wayland:
			return

		self.x = ctypes.CDLL("libX11.so.6")
		self.xt = ctypes.CDLL("libXtst.so.6")
		self.x.XOpenDisplay.restype = ctypes.c_void_p
		self.display = ctypes.c_void_p(self.x.XOpenDisplay(None))
		if not self.display:
			raise ValueError("No X11 display. Start Daedalus in your desktop session.")
		self.x.XKeysymToKeycode.restype = ctypes.c_ubyte
		self.x.XDefaultRootWindow.restype = ctypes.c_ulong
		self.pidAtom: int = self.x.XInternAtom(self.display, b"_NET_WM_PID", 0)
		self.hotkey: int = self.x.XKeysymToKeycode(self.display, KEYS["f12"])
		# Ctrl+Alt+F12 switches virtual terminals on many Linux desktops.
		for mask in (5, 7, 21, 23):
			self.x.XGrabKey(self.display, self.hotkey, mask, self.x.XDefaultRootWindow(self.display), 0, 1, 1)
		self.x.XSync(self.display, 0)

	def poll(self) -> None:
		if self.wayland:
			GLib.MainContext.default().iteration(False)
			return
		event: ctypes.Array = ctypes.create_string_buffer(256)
		if (self.takeover and self.takeover.taken()) or self.x.XCheckTypedEvent(self.display, 2, event):
			self.stop.set()

	def focused(self, pid: int) -> int:
		window = ctypes.c_ulong()
		self.x.XGetInputFocus(self.display, ctypes.byref(window), ctypes.byref(ctypes.c_int()))
		while window.value > 1:
			data = ctypes.c_void_p()
			count = ctypes.c_ulong()
			fmt = ctypes.c_int()
			self.x.XGetWindowProperty(self.display, window, self.pidAtom, 0, 1, 0, 0, ctypes.byref(ctypes.c_ulong()), ctypes.byref(fmt), ctypes.byref(count), ctypes.byref(ctypes.c_ulong()), ctypes.byref(data))
			if data:
				try:
					if fmt.value == 32 and count.value and ctypes.c_ulong.from_address(data.value).value == pid:
						return window.value
				finally:
					self.x.XFree(data)

			parent = ctypes.c_ulong()
			children = ctypes.c_void_p()
			self.x.XQueryTree(self.display, window, ctypes.byref(ctypes.c_ulong()), ctypes.byref(parent), ctypes.byref(children), ctypes.byref(ctypes.c_uint()))
			if children:
				self.x.XFree(children)
			window = parent
		raise ValueError("Cannot confirm X11 focus on the approved application.")

	def portal(self, interface: str, method: str, parameters: GLib.Variant) -> Any:
		return self.bus.call_sync(PORTAL, ROOT, interface, method, parameters, None, Gio.DBusCallFlags.NONE, 5000, None).unpack()

	def request(self, interface: str, method: str, signature: str, values: tuple, options: dict) -> dict:
		token: str = "daedalus" + secrets.token_hex(10)
		options["handle_token"] = GLib.Variant("s", token)
		sender: str = self.bus.get_unique_name()[1:].replace(".", "_")
		path: str = f"{ROOT}/request/{sender}/{token}"
		responses: list = []
		listener: int = self.bus.signal_subscribe(PORTAL, "org.freedesktop.portal.Request", "Response", path, None, Gio.DBusSignalFlags.NONE, lambda bus, name, obj, iface, signal, data: responses.append(data.unpack()))
		try:
			self.portal(interface, method, GLib.Variant(signature, (*values, options)))
			deadline: float = time.monotonic() + 90
			while not responses:
				if self.stop.wait(0.025) or time.monotonic() > deadline:
					raise ValueError("Desktop permission request stopped.")
				GLib.MainContext.default().iteration(False)

			if responses[0][0]:
				raise ValueError("Desktop permission was declined.")
			return responses[0][1]
		finally:
			self.bus.signal_unsubscribe(listener)

	def connect(self) -> None:
		if not self.wayland or self.session:
			return
		options: dict = {"session_handle_token": GLib.Variant("s", "daedalus" + secrets.token_hex(10))}
		self.session = self.request(REMOTE, "CreateSession", "(a{sv})", (), options)["session_handle"]
		self.bus.signal_subscribe(PORTAL, "org.freedesktop.portal.Session", "Closed", self.session, None, Gio.DBusSignalFlags.NONE, lambda *unused: self.stop.set())
		try:
			self.request(REMOTE, "SelectDevices", "(oa{sv})", (self.session,), {"types": GLib.Variant("u", 1)})
			devices: int = self.request(REMOTE, "Start", "(osa{sv})", (self.session, ""), {}).get("devices", 0)
			if not devices & 1:
				raise ValueError("Approve keyboard access in KDE.")
		except Exception:
			self.stop.set()
			raise

	def close(self) -> None:
		if self.session:
			self.bus.call_sync(PORTAL, self.session, "org.freedesktop.portal.Session", "Close", None, None, Gio.DBusCallFlags.NONE, 1000, None)
		elif not self.wayland:
			self.x.XCloseDisplay(self.display)

	def key(self, shortcut: str, check: Any) -> None:
		parts: list[str] = shortcut.strip().lower().replace("++", "+plus").split("+")
		if shortcut == "+":
			parts = ["plus"]
		if len(parts) > 4 or any(part not in ("ctrl", "alt", "shift", "meta") for part in parts[:-1]):
			raise ValueError("Unsupported keyboard shortcut.")
		if parts[-1] in ("ctrl", "shift", "alt"):
			raise ValueError("Specify a key after the modifier.")
		if parts[-1] in ("plus", "*"):
			parts[-1:] = ["shift", "=" if parts[-1] == "plus" else "8"]
		symbols: list[int] = []
		for part in parts:
			symbol: int = KEYS.get(part, 0)
			if not symbol and len(part) == 1 and part.isascii():
				symbol = ord(part)
			if not symbol:
				raise ValueError("Unsupported keyboard shortcut.")
			if not self.wayland:
				symbol = self.x.XKeysymToKeycode(self.display, symbol)
				if not symbol:
					raise ValueError("Key unavailable on this keyboard layout.")
			symbols.append(symbol)

		self.connect()
		held: list[int] = []
		if self.takeover:
			self.takeover.syntheticEscape = parts[-1] in ("esc", "escape")
		try:
			for symbol in symbols:
				check()
				if self.wayland:
					self.portal(REMOTE, "NotifyKeyboardKeysym", GLib.Variant("(oa{sv}iu)", (self.session, {}, symbol, 1)))
				elif not self.xt.XTestFakeKeyEvent(self.display, symbol, 1, 0):
					raise ValueError("X11 refused keyboard input.")
				held.append(symbol)
				if not self.wayland:
					self.x.XSync(self.display, 0)
					self.stop.wait(0.035)
		finally:
			for symbol in reversed(held):
				if self.wayland:
					self.portal(REMOTE, "NotifyKeyboardKeysym", GLib.Variant("(oa{sv}iu)", (self.session, {}, symbol, 0)))
				else:
					self.xt.XTestFakeKeyEvent(self.display, symbol, 0, 0)
			if not self.wayland:
				self.x.XSync(self.display, 0)
			if self.takeover:
				self.takeover.syntheticEscape = False

	def position(self, window: int) -> tuple[int, int, int]:
		child = ctypes.c_ulong()
		coords = (ctypes.c_int * 5)()
		if not self.x.XQueryPointer(self.display, window, ctypes.byref(ctypes.c_ulong()), ctypes.byref(child), *(ctypes.byref(coords, index * 4) for index in range(5))):
			raise ValueError("Cannot identify the pointer location.")
		return child.value, coords[0], coords[1]

	def pointer(self, window: int, x: int, y: int, steps: int, check: Any, right: bool = False) -> None:
		if self.wayland:
			raise ValueError("Use an accessible control name for Wayland clicks or scroll using the focused page.")
		check()
		if self.takeover and self.takeover.anchor is not None:
			self.takeover.anchor = (x, y)
			self.takeover.origin = (x, y)
			self.takeover.lastMove = time.monotonic()
		self.xt.XTestFakeMotionEvent(self.display, -1, x, y, 0)
		self.x.XSync(self.display, 0)
		check()
		button: int = 3 if right else 1
		if steps:
			button = 4 if steps > 0 else 5
		for _ in range(abs(steps) or 1):
			check()
			current: int = self.x.XDefaultRootWindow(self.display)
			actualX: int = -1
			actualY: int = -1
			while current and current != window:
				current, actualX, actualY = self.position(current)
			if current == window and (actualX != x or actualY != y) and max(abs(actualX - x), abs(actualY - y)) <= self.tolerance:
				check()
				self.xt.XTestFakeMotionEvent(self.display, -1, x, y, 0)
				self.x.XSync(self.display, 0)
				current = self.x.XDefaultRootWindow(self.display)
				while current and current != window:
					current, actualX, actualY = self.position(current)
			if current != window or actualX != x or actualY != y:
				raise ValueError("Another window covers this point or the pointer moved.")
			self.xt.XTestFakeButtonEvent(self.display, button, 1, 0)
			self.xt.XTestFakeButtonEvent(self.display, button, 0, 0)
			self.x.XSync(self.display, 0)
