"""A brown glow around every monitor's edge while Daedalus controls the desktop. Windows only, like Desktop Control.

Each glow is a borderless topmost window, transparent apart from its edge, that lets clicks through and is left out of screenshots,
so the desktop tools neither click it nor see it."""
import ctypes
import tkinter as tk
from ctypes import wintypes

# Brighter copper at the screen edge, fading to the logo's brown inward.
SHADES: tuple[str, ...] = ("#d08a50", "#b87644", "#a0643a", "#8a5634", "#7a4a32")
KEY: str = "#010203"
EX_STYLE: int = -20
LAYERED: int = 0x80000
TRANSPARENT: int = 0x20
TOOL_WINDOW: int = 0x80
NO_ACTIVATE: int = 0x08000000
EXCLUDE_FROM_CAPTURE: int = 0x11
# Semi-transparent, so the edge of what is underneath stays readable.
SHOWN_ALPHA: float = 0.5

def monitors() -> list[tuple[int, int, int, int]]:
	"""Each monitor's left, top, right and bottom."""
	found: list[tuple[int, int, int, int]] = []
	callback = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

	def collect(monitor: int, context: int, rect: ctypes.POINTER(wintypes.RECT), data: int) -> int:
		found.append((rect.contents.left, rect.contents.top, rect.contents.right, rect.contents.bottom))
		return 1

	ctypes.windll.user32.EnumDisplayMonitors(None, None, callback(collect), 0)
	return found

class Glow:
	def __init__(self, root: tk.Tk):
		# ponytail: monitors are read once at start; a monitor added later gets no glow until Daedalus restarts.
		# The windows exist from the start at alpha 0, because showing a new window later could take focus from the window being controlled.
		self.windows: list[tk.Toplevel] = []
		self.shown: bool = False
		for left, top, right, bottom in monitors():
			window: tk.Toplevel = tk.Toplevel(root, bg=KEY)
			window.overrideredirect(True)
			# Not "Daedalus": a second launch finds the main window by that title.
			window.title("Daedalus glow")
			window.geometry(f"{right - left}x{bottom - top}+{left}+{top}")
			window.attributes("-topmost", True, "-transparentcolor", KEY, "-alpha", 0.0)
			canvas: tk.Canvas = tk.Canvas(window, bg=KEY, highlightthickness=0, bd=0)
			canvas.pack(fill="both", expand=True)
			for inset, shade in enumerate(SHADES):
				canvas.create_rectangle(inset * 2, inset * 2, right - left - inset * 2 - 1, bottom - top - inset * 2 - 1, outline=shade, width=2)
			window.update_idletasks()
			handle: int = int(window.wm_frame(), 16)
			user: ctypes.WinDLL = ctypes.windll.user32
			user.SetWindowLongW(handle, EX_STYLE, user.GetWindowLongW(handle, EX_STYLE) | LAYERED | TRANSPARENT | TOOL_WINDOW | NO_ACTIVATE)
			user.SetWindowDisplayAffinity(handle, EXCLUDE_FROM_CAPTURE)
			self.windows.append(window)

	def show(self, on: bool) -> None:
		if on == self.shown:
			return
		self.shown = on
		for window in self.windows:
			window.attributes("-alpha", SHOWN_ALPHA if on else 0.0)
			if on:
				window.lift()
