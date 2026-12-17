"""Export only the approved foreground window. Never fall back to the entire screen."""
import io
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from tools._live import capture

def export(desktop: Any, args: dict, stop: threading.Event) -> str:
	key: str = args.get("window", desktop.target)
	if args.get("clipboard"):
		if "record" in args:
			raise ValueError("Choose either recording or clipboard capture.")
		png: bytes = capture(desktop, key, stop, True)
		if "shape" in args:
			from tools._markup import render
			png = render(png, args)
		if os.name == "nt":
			import win32clipboard as clipboard
			from PIL import Image

			buffer = io.BytesIO()
			with Image.open(io.BytesIO(png)) as image:
				image.convert("RGB").save(buffer, "BMP")
			desktop.window(args, stop, True)
			clipboard.OpenClipboard()
			try:
				clipboard.EmptyClipboard()
				clipboard.SetClipboardData(clipboard.CF_DIB, buffer.getvalue()[14:])
			finally:
				clipboard.CloseClipboard()
		else:
			desktop.guard()
			command: list[str] = ["wl-copy", "--type", "image/png"] if desktop.input.wayland else ["xclip", "-selection", "clipboard", "-t", "image/png", "-i"]
			subprocess.run(command, input=png, check=True, timeout=4, stdout=subprocess.DEVNULL)
		return "Copied the approved window to the clipboard."

	seconds: int = args["record"]
	if not 1 <= seconds <= 15:
		raise ValueError("Record between 1 and 15 seconds.")
	encoder: str | None = shutil.which("ffmpeg")
	if not encoder:
		raise ValueError("Window recording requires FFmpeg.")
	folder: Path = Path.home() / "Videos" / "Daedalus"
	folder.mkdir(parents=True, exist_ok=True)
	output: Path = folder / f"window-{uuid.uuid4().hex}.webm"
	with tempfile.TemporaryDirectory(dir=folder) as temp:
		clip: Path = Path(temp, "window.webm")
		command = [encoder, "-loglevel", "error", "-f", "image2pipe", "-framerate", "5", "-vcodec", "png", "-i", "-", "-an", "-pix_fmt", "yuv420p", "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", str(clip)]
		with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
			try:
				start: float = time.monotonic()
				for index in range(seconds * 5):
					if stop.wait(max(0, start + index / 5 - time.monotonic())):
						raise ValueError("Recording stopped.")
					frame: bytes = capture(desktop, key, stop)
					if time.monotonic() > start + seconds + 1:
						raise ValueError("Window capture is too slow for recording.")
					process.stdin.write(frame)
				process.stdin.close()
				if process.wait(timeout=10) or stop.is_set():
					raise ValueError("Recording stopped or FFmpeg failed.")
			finally:
				if process.poll() is None:
					process.kill()
		clip.rename(output)
	return f"Saved silent window recording to {output}."
