import threading
from pathlib import Path

NAME: str = "screenshot"
DESCRIPTION: str = "Save an approved window PNG locally. Optional question uses local vision only."
PARAMETERS: dict = {
	"window": ("string?", "ID from list_windows, required in Full control"),
	"entire": ("boolean?", "All displays on this desktop. Requires Full control and manual approval."),
	"record": ("integer?", "Record 1 to 15 seconds without audio"),
	"shape": ("string?", "Clipboard only. Crop region or draw box or line in window pixels"),
	"x": ("integer?", "First x"),
	"y": ("integer?", "First y"),
	"right": ("integer?", "Second x"),
	"bottom": ("integer?", "Second y"),
	"clipboard": ("boolean?", "Replace the clipboard with the window image"),
	"question": ("string?", "Question for the running local vision model"),
}

def run(path: Path, args: dict, stop: threading.Event, snapshots: dict[Path, bytes]) -> str:
	import base64
	import io
	import tempfile
	import win32gui
	from PIL import ImageGrab

	grant = args["_desktop"]
	hwnd: int = grant.activate(args, stop)
	if "record" in args or args.get("clipboard"):
		from .._capture import export
		return export(grant, args, stop)
	_, _, width, height = win32gui.GetClientRect(hwnd)
	if width * height <= 0:
		raise ValueError("Choose a visible window.")
	image = ImageGrab.grab(window=hwnd)
	if image.size != (width, height):
		raise ValueError("Window size changed during capture. Try again.")
	grant.window(args, stop)
	if image.getbbox() is None:
		# Some GPU-rendered windows return black pixels through PrintWindow.
		if grant.target:
			raise ValueError("Blank window capture. Screen capture is unavailable with one-window access.")

		def visibleBounds() -> tuple[int, int, int, int]:
			grant.window(args, stop, True)
			left, top = win32gui.ClientToScreen(hwnd, (0, 0))
			right: int = left + width
			bottom: int = top + height
			if win32gui.GetClientRect(hwnd) != (0, 0, width, height):
				raise ValueError("Window resized during capture.")
			previousWindow: int = 3
			other: int = win32gui.GetWindow(hwnd, previousWindow)
			while other:
				grant.check(stop)
				if win32gui.IsWindowVisible(other) and not win32gui.IsIconic(other):
					x1, y1, x2, y2 = win32gui.GetWindowRect(other)
					if x1 < right and x2 > left and y1 < bottom and y2 > top:
						raise ValueError("Another window covers the capture area.")
				other = win32gui.GetWindow(other, previousWindow)
			return left, top, right, bottom

		bounds: tuple = visibleBounds()
		image = ImageGrab.grab(bbox=bounds, all_screens=True)
		if visibleBounds() != bounds or image.size != (width, height) or image.getbbox() is None:
			raise ValueError("Window moved or the screenshot was blank. No image attached.")
	if "_capture" in args:
		png: io.BytesIO = io.BytesIO()
		image.save(png, "PNG")
		grant.check(stop)
		args["_capture"](png.getvalue())
		result: str = f"Attached {image.width}x{image.height} screenshot to this reply. The user can click it to open the full image."
	else:
		folder: Path = Path.home() / ".daedalus" / "screenshots"
		folder.mkdir(parents=True, exist_ok=True)
		with tempfile.NamedTemporaryFile(dir=folder, suffix=".png", delete=False) as file:
			image.save(file, "PNG")
		result = f"Saved {image.width}x{image.height} window capture to {file.name}"
	window: str = args.get("window", grant.target)
	result += f"\nCaptured window {window}. Complete remaining user instructions before replying. If the user asked to close this window after capture, call close_window with this ID and check its result."
	if args.get("question"):
		image.thumbnail((1536, 1536))
		buffer: io.BytesIO = io.BytesIO()
		image.save(buffer, "PNG")
		grant.check(stop)
		try:
			return result + "\n" + args["_vision"](args["question"], base64.b64encode(buffer.getvalue()).decode("ascii"))
		except (ValueError, OSError) as error:
			return result + f"\nVision unavailable: {error}"
	return result
