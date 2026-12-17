"""Watch the selected shortcut until the app closes its private pipe."""
import ctypes
import os
import re
import sys
import threading
from ctypes import wintypes

def shortcutParts(shortcut: str) -> tuple[str, str]:
	if "+" not in shortcut:
		shortcut = "Ctrl+Shift+" + shortcut
	match: re.Match | None = re.fullmatch(r"(Ctrl\+Shift|Ctrl\+Alt|Alt\+Shift)\+(Space|[A-Z]|F[1-9]|F1[01])", shortcut.strip(), re.I | re.ASCII)
	if not match:
		raise ValueError("Use Ctrl+Shift, Ctrl+Alt or Alt+Shift with Space, a letter or F1 through F11.")
	key: str = match[2].upper()
	if key == "SPACE":
		key = "Space"
	return match[1].title(), key

def watch() -> None:
	shortcut: str = sys.argv[1] if len(sys.argv) > 1 else "Space"
	modifiers, shortcut = shortcutParts(shortcut)
	mask: int = {"Ctrl+Shift": 6, "Ctrl+Alt": 3, "Alt+Shift": 5}[modifiers]
	code: int = 32
	symbol: int = 32
	if len(shortcut) == 1:
		code = ord(shortcut)
		symbol = ord(shortcut.lower())
	elif shortcut != "Space":
		code = 111 + int(shortcut[1:])
		symbol = 0xffbd + int(shortcut[1:])
	stop: threading.Event = threading.Event()

	def disconnect() -> None:
		os.read(0, 1)
		stop.set()

	threading.Thread(target=disconnect, daemon=True).start()
	if os.name == "nt":
		user = ctypes.windll.user32
		if not user.RegisterHotKey(None, 2, 0x4000 | mask, code):
			raise ValueError("Shortcut already in use.")
		try:
			message = wintypes.MSG()
			print("ready", flush=True)
			while not stop.wait(0.04):
				if user.PeekMessageW(ctypes.byref(message), None, 0x0312, 0x0312, 1):
					print("show", flush=True)
		finally:
			user.UnregisterHotKey(None, 2)
		return

	if os.environ.get("XDG_SESSION_TYPE") == "wayland":
		from pathlib import Path
		sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
		from tools._linux_input import Input, PORTAL, GLib, Gio

		client = Input(stop)
		interface: str = "org.freedesktop.portal.GlobalShortcuts"
		client.session = client.request(interface, "CreateSession", "(a{sv})", (), {"session_handle_token": GLib.Variant("s", "bar" + str(os.getpid()))})["session_handle"]
		try:
			trigger: str = modifiers.upper() + "+" + ("space" if shortcut == "Space" else shortcut)
			bindings: list = [("show", {"description": GLib.Variant("s", "Show Daedalus command bar"), "preferred_trigger": GLib.Variant("s", trigger)}), ("stop", {"description": GLib.Variant("s", "Stop Daedalus voice and desktop control"), "preferred_trigger": GLib.Variant("s", "CTRL+SHIFT+F12")})]
			def activated(bus, sender, path, iface, signal, parameters) -> None:
				values: tuple = parameters.unpack()
				if values[0] == client.session and values[1] in ("show", "stop"):
					print(values[1], flush=True)

			client.bus.signal_subscribe(PORTAL, interface, "Activated", None, None, Gio.DBusSignalFlags.NONE, activated)
			response: dict = client.request(interface, "BindShortcuts", "(oa(sa{sv})sa{sv})", (client.session, bindings, ""), {})
			if not response.get("shortcuts"):
				raise ValueError("No KDE shortcuts were approved.")
			print("ready", flush=True)
			while not stop.wait(0.04):
				GLib.MainContext.default().iteration(False)
		finally:
			client.close()
		return
	x = ctypes.CDLL("libX11.so.6")
	x.XOpenDisplay.restype = ctypes.c_void_p
	display = ctypes.c_void_p(x.XOpenDisplay(None))
	if not display:
		raise ValueError("No X11 display.")
	try:
		root: int = x.XDefaultRootWindow(display)
		key: int = x.XKeysymToKeycode(display, symbol)
		if not key:
			raise ValueError("Shortcut key is unavailable.")
		state: int = {"Ctrl+Shift": 5, "Ctrl+Alt": 12, "Alt+Shift": 9}[modifiers]
		for locks in (0, 2, 16, 18):
			x.XGrabKey(display, key, state | locks, root, 0, 1, 1)
		x.XSync(display, 0)
		event = ctypes.create_string_buffer(256)
		escape: int = x.XKeysymToKeycode(display, 0xff1b)
		keys = (ctypes.c_ubyte * 32)()
		pressed: bool = False
		print("ready", flush=True)
		while not stop.wait(0.04):
			x.XQueryKeymap(display, keys)
			down: bool = bool(keys[escape // 8] & (1 << (escape % 8)))
			if down and not pressed:
				print("escape", flush=True)
			pressed = down
			if x.XCheckTypedEvent(display, 2, event):
				print("show", flush=True)
	finally:
		x.XCloseDisplay(display)

if __name__ == "__main__":
	watch()
