"""Watch Ctrl+Shift+Space until the app closes its private pipe."""
import ctypes
import os
import threading
from ctypes import wintypes

def watch() -> None:
	stop: threading.Event = threading.Event()

	def disconnect() -> None:
		os.read(0, 1)
		stop.set()

	threading.Thread(target=disconnect, daemon=True).start()
	if os.name == "nt":
		user = ctypes.windll.user32
		if not user.RegisterHotKey(None, 2, 0x4006, 32):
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
		raise ValueError("Use the in-app shortcut on Wayland.")
	x = ctypes.CDLL("libX11.so.6")
	x.XOpenDisplay.restype = ctypes.c_void_p
	display = ctypes.c_void_p(x.XOpenDisplay(None))
	if not display:
		raise ValueError("No X11 display.")
	try:
		root: int = x.XDefaultRootWindow(display)
		key: int = x.XKeysymToKeycode(display, 32)
		for mask in (5, 7, 21, 23):
			x.XGrabKey(display, key, mask, root, 0, 1, 1)
		x.XSync(display, 0)
		event = ctypes.create_string_buffer(256)
		print("ready", flush=True)
		while not stop.wait(0.04):
			if x.XCheckTypedEvent(display, 2, event):
				print("show", flush=True)
	finally:
		x.XCloseDisplay(display)

if __name__ == "__main__":
	watch()
