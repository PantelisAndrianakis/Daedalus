import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from PIL import Image, ImageChops, ImageGrab, ImageStat

from ..coding_tools import scratchFolder

def bounded(value: int, low: int, high: float = float("inf")) -> int:
	if type(value) is not int or not low <= value <= high:
		raise ValueError(f"Expected an integer of at least {low}." if high == float("inf") else f"Expected an integer between {low} and {high}.")
	return value

def wait(args: dict, stop: threading.Event, deadline: float) -> None:
	while True:
		args["_desktop"].window(args, stop, True)
		remaining: float = deadline - time.monotonic()
		if remaining <= 0:
			return

		stop.wait(min(remaining, 0.025))

def frame(args: dict, stop: threading.Event) -> Image.Image:
	import win32gui

	hwnd: int = args["_desktop"].window(args, stop, True)
	_, _, width, height = win32gui.GetClientRect(hwnd)
	bounded(width * height, 1)
	image: Image.Image = ImageGrab.grab(window=hwnd)
	args["_desktop"].window(args, stop, True)
	if image.size != (width, height) or image.getbbox() is None:
		raise ValueError("Blank or resized client area. Use a window that supports window capture.")
	return image.convert("RGB")

def difference(first: Image.Image, second: Image.Image) -> float:
	if first.size != second.size:
		raise ValueError("Frame dimensions differ.")

	return sum(ImageStat.Stat(ImageChops.difference(first, second)).mean) * 100 / (3 * 255)

def folder(args: dict) -> Path:
	return Path(tempfile.mkdtemp(prefix="playtest-", dir=scratchFolder(args["_session"])))

def samples(args: dict, stop: threading.Event) -> Iterator[Image.Image]:
	count: int = bounded(args.get("count", 5), 2, 30)
	interval: int = bounded(args.get("interval_ms", 250), 50, 2000)
	args["_desktop"].activate(args, stop)
	for index in range(count):
		if index:
			wait(args, stop, time.monotonic() + interval / 1000)

		yield frame(args, stop)
